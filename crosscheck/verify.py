"""Deterministic verification of claims against a pack (SPEC_V01 §4, v0.2 additions).

Six fixed primitives, no expression evaluation. Every result is
``{id, kind, verdict, evidence, detail}`` and every ``evidence`` carries both
``expected`` and ``actual`` so a failure can be read without re-running anything.

Verdicts
    VERIFIED      the check ran and matched
    REFUTED       the check ran and disagreed, or the file/column/row is missing
    UNVERIFIABLE  the primitive could not take a value (quote not found, several
                  rows match, empty set, unreadable file)
    INVALID       the claim itself is malformed (unknown kind, bad path, wrong types,
                  bad ``depends_on``, circular dependency)
    INVALIDATED   the claim was not judged on its own: something it depends on was
                  refuted or invalid. ``verdict_before_invalidation`` keeps what the
                  check itself said
    OBSERVED      ``observe: true``: the claim states no expected value, the tool
                  reports the actual one

``depends_on`` and ``observe`` follow reverify (MIT): a claim may name other
claims it rests on, and a claim may ask for a value instead of asserting one.
"""

import csv
import platform
import re
import statistics
import time

from . import __version__
from .pack import Pack, is_safe_relpath, load_claims, pack_sha256

VERIFIED = "VERIFIED"
REFUTED = "REFUTED"
UNVERIFIABLE = "UNVERIFIABLE"
INVALID = "INVALID"
INVALIDATED = "INVALIDATED"
OBSERVED = "OBSERVED"

KINDS = ("file_hash", "csv_cell", "csv_shape", "csv_column_mean", "sample_n", "text_number")
# A claim that states one of these is not an observation.
EXPECTED_KEYS = ("expected", "value", "sha256", "rows", "cols")
NUMBER_RE = re.compile(r"[-+]?\d[\d,]*\.?\d*")
MARKS = {VERIFIED: "✓", REFUTED: "✗", UNVERIFIABLE: "?", INVALID: "✗",
         INVALIDATED: "!", OBSERVED: "·"}
# Verdicts that make everything depending on them invalid.
BREAKS_DEPENDENTS = (REFUTED, INVALID, INVALIDATED)


class MalformedClaim(Exception):
    """The claim's parameters are missing or of the wrong type."""


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _as_float(value):
    """Return ``value`` as a float, or ``None`` when it is not numeric."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _tol(params):
    """Return the tolerance, defaulting to 0; raises for a bad value."""
    tol = params.get("tol", 0)
    if not _is_number(tol) or tol < 0:
        raise MalformedClaim("'tol' must be a non-negative number")
    return float(tol)


def _where(params):
    """Return the ``where`` filter as a dict; raises when it is not an object."""
    where = params.get("where") or {}
    if not isinstance(where, dict):
        raise MalformedClaim("'where' must be an object of column: value")
    return where


def _evidence(expected, actual, tol=None, **extra):
    """Build an evidence dict; ``expected`` and ``actual`` are always present."""
    evidence = {"expected": expected, "actual": actual, "tol": tol}
    evidence.update(extra)
    return evidence


def _missing_columns(header, names):
    return [name for name in names if name not in header]


def _match(rows, where):
    """Rows whose cells equal every ``where`` value (compared as text)."""
    if not where:
        return list(rows)
    wanted = {col: str(val) for col, val in where.items()}
    return [row for row in rows if all(row.get(col) == val for col, val in wanted.items())]


def _load_table(pack, rel, expected):
    """Return ``(header, rows, failure)``; ``failure`` is a ready result tuple."""
    if not pack.exists(rel):
        return None, None, (REFUTED, _evidence(expected, None), f"file not found: {rel}")
    try:
        header, rows = pack.read_csv(rel)
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        return None, None, (UNVERIFIABLE, _evidence(expected, None), f"cannot read {rel}: {exc}")
    return header, rows, None


def _check_file_hash(pack, params):
    """Compare the file's sha256 with the claimed one."""
    want = params.get("sha256")
    if not isinstance(want, str) or not want:
        raise MalformedClaim("file_hash requires a 'sha256' string")
    expected = want.lower()
    path = pack.path(params["file"])
    if not path.exists():
        return REFUTED, _evidence(expected, None), f"file not found: {params['file']}"
    if not path.is_file():
        return UNVERIFIABLE, _evidence(expected, None), f"not a regular file: {params['file']}"
    try:
        actual = pack.sha256(params["file"])
    except OSError as exc:
        return UNVERIFIABLE, _evidence(expected, None), f"cannot read {params['file']}: {exc}"
    if actual == expected:
        return VERIFIED, _evidence(expected, actual), "sha256 matches"
    return REFUTED, _evidence(expected, actual), "sha256 differs"


def _check_csv_cell(pack, params):
    """Read one cell selected by ``where`` and compare it with ``expected``."""
    column = params.get("column")
    if not isinstance(column, str) or not column:
        raise MalformedClaim("csv_cell requires a 'column' string")
    if "expected" not in params:
        raise MalformedClaim("csv_cell requires 'expected'")
    expected = params["expected"]
    if not isinstance(expected, (str, int, float)) or isinstance(expected, bool):
        raise MalformedClaim("csv_cell 'expected' must be a string or a number")
    tol = _tol(params)
    where = _where(params)

    header, rows, failure = _load_table(pack, params["file"], expected)
    if failure:
        return failure
    missing = _missing_columns(header, [column] + list(where))
    if missing:
        return (REFUTED, _evidence(expected, f"column not found: {', '.join(missing)}"),
                "column not found")
    matched = _match(rows, where)
    if not matched:
        return REFUTED, _evidence(expected, "no matching row"), "no row matches 'where'"
    if len(matched) > 1:
        return (UNVERIFIABLE, _evidence(expected, None, matched_rows=len(matched)),
                f"{len(matched)} rows match 'where'")
    text = matched[0].get(column) or ""
    actual_num, expected_num = _as_float(text), _as_float(expected)
    if actual_num is not None and expected_num is not None:
        ok = abs(actual_num - expected_num) <= tol
        return (VERIFIED if ok else REFUTED), _evidence(expected, actual_num, tol), (
            "value matches" if ok else "value differs")
    ok = text == str(expected)
    return (VERIFIED if ok else REFUTED), _evidence(expected, text, tol), (
        "text matches" if ok else "text differs")


def _check_csv_shape(pack, params):
    """Check the number of data rows (header excluded) and/or columns."""
    rows_wanted, cols_wanted = params.get("rows"), params.get("cols")
    if rows_wanted is None and cols_wanted is None:
        raise MalformedClaim("csv_shape needs 'rows' and/or 'cols'")
    for name, value in (("rows", rows_wanted), ("cols", cols_wanted)):
        if value is not None and (not _is_int(value) or value < 0):
            raise MalformedClaim(f"csv_shape '{name}' must be a non-negative integer")

    header, rows, failure = _load_table(pack, params["file"], None)
    if failure:
        return failure
    expected, actual = {}, {}
    if rows_wanted is not None:
        expected["rows"], actual["rows"] = rows_wanted, len(rows)
    if cols_wanted is not None:
        expected["cols"], actual["cols"] = cols_wanted, len(header)
    evidence = _evidence(expected, actual, rows=len(rows), cols=len(header))
    if expected == actual:
        return VERIFIED, evidence, "shape matches"
    return REFUTED, evidence, "shape differs"


def _check_csv_column_mean(pack, params):
    """Compare the mean of one column (optionally filtered) with ``expected``."""
    column = params.get("column")
    if not isinstance(column, str) or not column:
        raise MalformedClaim("csv_column_mean requires a 'column' string")
    expected = params.get("expected")
    if not _is_number(expected):
        raise MalformedClaim("csv_column_mean 'expected' must be a number")
    tol = _tol(params)
    where = _where(params)

    header, rows, failure = _load_table(pack, params["file"], expected)
    if failure:
        return failure
    missing = _missing_columns(header, [column] + list(where))
    if missing:
        return (REFUTED, _evidence(expected, f"column not found: {', '.join(missing)}", tol),
                "column not found")
    values = []
    for row in _match(rows, where):
        value = _as_float(row.get(column))
        if value is None:
            return (UNVERIFIABLE, _evidence(expected, None, tol),
                    f"non-numeric cell in column {column!r}")
        values.append(value)
    if not values:
        return UNVERIFIABLE, _evidence(expected, None, tol), "no rows to average"
    actual = statistics.fmean(values)
    ok = abs(actual - float(expected)) <= tol
    return ((VERIFIED if ok else REFUTED), _evidence(expected, actual, tol, n=len(values)),
            "mean matches" if ok else "mean differs")


def _check_sample_n(pack, params):
    """Count the rows matching ``where`` and compare with ``expected``."""
    expected = params.get("expected")
    if not _is_int(expected):
        raise MalformedClaim("sample_n 'expected' must be an integer")
    where = _where(params)

    header, rows, failure = _load_table(pack, params["file"], expected)
    if failure:
        return failure
    missing = _missing_columns(header, list(where))
    if missing:
        return (REFUTED, _evidence(expected, f"column not found: {', '.join(missing)}"),
                "column not found")
    actual = len(_match(rows, where))
    ok = actual == expected
    return (VERIFIED if ok else REFUTED), _evidence(expected, actual), (
        "count matches" if ok else "count differs")


def _check_text_number(pack, params):
    """Find ``quote`` in the file text and check that it contains ``value``."""
    quote = params.get("quote")
    if not isinstance(quote, str) or not quote:
        raise MalformedClaim("text_number requires a 'quote' string")
    value = params.get("value")
    if not _is_number(value):
        raise MalformedClaim("text_number 'value' must be a number")
    tol = _tol(params)
    rel = params["file"]
    if not pack.exists(rel):
        return REFUTED, _evidence(value, None, tol), f"file not found: {rel}"
    try:
        text = pack.read_text(rel)
    except (OSError, UnicodeDecodeError) as exc:
        return UNVERIFIABLE, _evidence(value, None, tol), f"cannot read {rel}: {exc}"
    if quote not in text:
        return UNVERIFIABLE, _evidence(value, None, tol), "quote not found"
    numbers = [float(raw.replace(",", "")) for raw in NUMBER_RE.findall(quote)]
    ok = any(abs(number - float(value)) <= tol for number in numbers)
    return (VERIFIED if ok else REFUTED), _evidence(value, numbers, tol), (
        "number found in quote" if ok else "no number in quote matches")


HANDLERS = {
    "file_hash": _check_file_hash,
    "csv_cell": _check_csv_cell,
    "csv_shape": _check_csv_shape,
    "csv_column_mean": _check_csv_column_mean,
    "sample_n": _check_sample_n,
    "text_number": _check_text_number,
}


# --- observe: report the actual value, assert nothing -------------------------

def _observe_file_hash(pack, params):
    """Report the file's sha256."""
    path = pack.path(params["file"])
    if not path.exists():
        return UNVERIFIABLE, _evidence(None, None), f"file not found: {params['file']}"
    if not path.is_file():
        return UNVERIFIABLE, _evidence(None, None), f"not a regular file: {params['file']}"
    try:
        actual = pack.sha256(params["file"])
    except OSError as exc:
        return UNVERIFIABLE, _evidence(None, None), f"cannot read {params['file']}: {exc}"
    return OBSERVED, _evidence(None, actual), "sha256 observed"


def _observe_csv_cell(pack, params):
    """Report the value of one cell selected by ``where``."""
    column = params.get("column")
    if not isinstance(column, str) or not column:
        raise MalformedClaim("csv_cell requires a 'column' string")
    where = _where(params)
    header, rows, failure = _load_table(pack, params["file"], None)
    if failure:
        return UNVERIFIABLE, failure[1], failure[2]
    missing = _missing_columns(header, [column] + list(where))
    if missing:
        return (UNVERIFIABLE, _evidence(None, f"column not found: {', '.join(missing)}"),
                "column not found")
    matched = _match(rows, where)
    if not matched:
        return UNVERIFIABLE, _evidence(None, "no matching row"), "no row matches 'where'"
    if len(matched) > 1:
        return (UNVERIFIABLE, _evidence(None, None, matched_rows=len(matched)),
                f"{len(matched)} rows match 'where'")
    text = matched[0].get(column) or ""
    number = _as_float(text)
    return OBSERVED, _evidence(None, number if number is not None else text), "cell observed"


def _observe_csv_shape(pack, params):
    """Report the row and column counts."""
    header, rows, failure = _load_table(pack, params["file"], None)
    if failure:
        return UNVERIFIABLE, failure[1], failure[2]
    evidence = _evidence(None, {"rows": len(rows), "cols": len(header)},
                         rows=len(rows), cols=len(header))
    return OBSERVED, evidence, "shape observed"


def _observe_csv_column_mean(pack, params):
    """Report the mean of one column (optionally filtered)."""
    column = params.get("column")
    if not isinstance(column, str) or not column:
        raise MalformedClaim("csv_column_mean requires a 'column' string")
    where = _where(params)
    header, rows, failure = _load_table(pack, params["file"], None)
    if failure:
        return UNVERIFIABLE, failure[1], failure[2]
    missing = _missing_columns(header, [column] + list(where))
    if missing:
        return (UNVERIFIABLE, _evidence(None, f"column not found: {', '.join(missing)}"),
                "column not found")
    values = []
    for row in _match(rows, where):
        value = _as_float(row.get(column))
        if value is None:
            return (UNVERIFIABLE, _evidence(None, None),
                    f"non-numeric cell in column {column!r}")
        values.append(value)
    if not values:
        return UNVERIFIABLE, _evidence(None, None), "no rows to average"
    return (OBSERVED, _evidence(None, statistics.fmean(values), n=len(values)),
            "mean observed")


def _observe_sample_n(pack, params):
    """Report how many rows match ``where``."""
    where = _where(params)
    header, rows, failure = _load_table(pack, params["file"], None)
    if failure:
        return UNVERIFIABLE, failure[1], failure[2]
    missing = _missing_columns(header, list(where))
    if missing:
        return (UNVERIFIABLE, _evidence(None, f"column not found: {', '.join(missing)}"),
                "column not found")
    return OBSERVED, _evidence(None, len(_match(rows, where))), "count observed"


def _observe_text_number(pack, params):
    """Report every number inside a quoted sentence."""
    quote = params.get("quote")
    if not isinstance(quote, str) or not quote:
        raise MalformedClaim("text_number requires a 'quote' string")
    rel = params["file"]
    if not pack.exists(rel):
        return UNVERIFIABLE, _evidence(None, None), f"file not found: {rel}"
    try:
        text = pack.read_text(rel)
    except (OSError, UnicodeDecodeError) as exc:
        return UNVERIFIABLE, _evidence(None, None), f"cannot read {rel}: {exc}"
    if quote not in text:
        return UNVERIFIABLE, _evidence(None, None), "quote not found"
    numbers = [float(raw.replace(",", "")) for raw in NUMBER_RE.findall(quote)]
    return OBSERVED, _evidence(None, numbers), "numbers in quote observed"


OBSERVERS = {
    "file_hash": _observe_file_hash,
    "csv_cell": _observe_csv_cell,
    "csv_shape": _observe_csv_shape,
    "csv_column_mean": _observe_csv_column_mean,
    "sample_n": _observe_sample_n,
    "text_number": _observe_text_number,
}


def _result(claim, verdict, evidence, detail):
    """One result record: the five fields SPEC_V01 §4 lists."""
    return {
        "id": claim.get("id") if isinstance(claim, dict) else None,
        "kind": claim.get("kind") if isinstance(claim, dict) else None,
        "verdict": verdict,
        "evidence": evidence,
        "detail": detail,
    }


def check_claim(pack, claim):
    """Check one claim and return its result record.

    With ``observe: true`` the claim states no expected value: the primitive
    reports the actual one and the verdict is ``OBSERVED``.
    """
    if not isinstance(claim, dict):
        return _result({}, INVALID, _evidence(None, None), "claim must be an object")
    cid = claim.get("id")
    if not isinstance(cid, str) or not cid:
        return _result(claim, INVALID, _evidence(None, None), "claim needs a string 'id'")
    kind = claim.get("kind")
    if kind not in KINDS:
        return _result(claim, INVALID, _evidence(None, None), f"unknown kind: {kind!r}")
    params = claim.get("params")
    if not isinstance(params, dict):
        return _result(claim, INVALID, _evidence(None, None), "'params' must be an object")
    rel = params.get("file")
    if not isinstance(rel, str) or not rel:
        return _result(claim, INVALID, _evidence(params.get("expected"), None),
                       "'params.file' must be a non-empty string")
    if not is_safe_relpath(rel):
        return _result(claim, INVALID, _evidence(params.get("expected"), None),
                       f"unsafe path: {rel!r}")
    observe = claim.get("observe")
    if observe is not None and not isinstance(observe, bool):
        return _result(claim, INVALID, _evidence(None, None), "'observe' must be a boolean")
    if observe:
        stated = [name for name in EXPECTED_KEYS if name in params]
        if stated:
            return _result(claim, INVALID, _evidence(params[stated[0]], None),
                           f"an observe claim must not state {stated[0]!r}")
        try:
            verdict, evidence, detail = OBSERVERS[kind](pack, params)
        except MalformedClaim as exc:
            return _result(claim, INVALID, _evidence(None, None), f"malformed claim: {exc}")
        return _result(claim, verdict, evidence, detail)
    try:
        verdict, evidence, detail = HANDLERS[kind](pack, params)
    except MalformedClaim as exc:
        return _result(claim, INVALID, _evidence(params.get("expected"), None, params.get("tol")),
                       f"malformed claim: {exc}")
    return _result(claim, verdict, evidence, detail)


# --- dependencies -------------------------------------------------------------

def _find_cycle(start, edges):
    """Return a cycle path that starts and ends at ``start``, or ``None``."""
    stack = [(start, [start])]
    seen = set()
    while stack:
        node, path = stack.pop()
        for dep in edges.get(node, ()):
            if dep == start:
                return path + [start]
            if dep in seen:
                continue
            seen.add(dep)
            stack.append((dep, path + [dep]))
    return None


def apply_dependencies(claims, results):
    """Apply ``depends_on`` to a result list and return the new list.

    * a malformed ``depends_on``, an unknown id, an ambiguous id or a circular
      dependency makes the claim ``INVALID``;
    * a claim whose dependency ended ``REFUTED``, ``INVALID`` or ``INVALIDATED``
      becomes ``INVALIDATED`` and keeps ``verdict_before_invalidation``.
      Invalidation is transitive: it is repeated until nothing changes.
    """
    results = [dict(item) for item in results]
    ids = {}
    for claim in claims:
        if isinstance(claim, dict) and isinstance(claim.get("id"), str):
            ids.setdefault(claim["id"], []).append(claim)
    ambiguous = {cid for cid, found in ids.items() if len(found) > 1}

    edges = {}
    for claim, result in zip(claims, results):
        if not isinstance(claim, dict):
            continue
        cid = claim.get("id")
        depends = claim.get("depends_on")
        if depends is None:
            continue
        result["depends_on"] = depends if isinstance(depends, list) else None
        if not isinstance(depends, list) or not all(
                isinstance(dep, str) and dep for dep in depends):
            result.update(verdict=INVALID, detail="'depends_on' must be a list of claim ids")
            continue
        unknown = [dep for dep in depends if dep not in ids]
        if unknown:
            result.update(verdict=INVALID,
                          detail=f"depends_on names unknown claim {unknown[0]}")
            continue
        unclear = [dep for dep in depends if dep in ambiguous]
        if unclear:
            result.update(verdict=INVALID,
                          detail=f"depends_on names ambiguous claim id {unclear[0]}")
            continue
        edges[cid] = list(depends)

    for cid in sorted(edges):
        cycle = _find_cycle(cid, edges)
        if cycle:
            index = next(i for i, claim in enumerate(claims)
                         if isinstance(claim, dict) and claim.get("id") == cid)
            results[index].update(
                verdict=INVALID,
                detail="circular depends_on: " + " -> ".join(cycle),
            )

    by_id = {}
    for claim, result in zip(claims, results):
        if isinstance(claim, dict) and isinstance(claim.get("id"), str):
            by_id.setdefault(claim["id"], result)

    changed = True
    while changed:
        changed = False
        for cid, deps in edges.items():
            result = by_id[cid]
            if result["verdict"] == INVALIDATED or result["verdict"] == INVALID:
                continue
            for dep in deps:
                dep_verdict = by_id[dep]["verdict"]
                if dep_verdict in BREAKS_DEPENDENTS:
                    result["verdict_before_invalidation"] = result["verdict"]
                    result.update(
                        verdict=INVALIDATED,
                        detail=f"depends on {dep} ({dep_verdict})",
                    )
                    changed = True
                    break
    return results


def summarize(results):
    """Count the verdicts of a result list."""
    counts = {verdict: 0 for verdict in (VERIFIED, REFUTED, UNVERIFIABLE, INVALID,
                                         INVALIDATED, OBSERVED)}
    for item in results:
        counts[item["verdict"]] = counts.get(item["verdict"], 0) + 1
    return {"total": len(results), **{k.lower(): v for k, v in counts.items()}}


def exit_code(results):
    """0 when nothing is wrong, 1 with any REFUTED/INVALID/INVALIDATED, 2 with only UNVERIFIABLE.

    An ``OBSERVED`` result states nothing, so it does not change the exit code.
    """
    verdicts = {item["verdict"] for item in results}
    if verdicts & set(BREAKS_DEPENDENTS):
        return 1
    if UNVERIFIABLE in verdicts:
        return 2
    return 0


def receipt(pack_dir, pack_sha):
    """What a third party needs to replay this run (borrowed from reverify's receipt)."""
    return {
        "pack_sha256": pack_sha,
        "crosscheck": __version__,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "replay": f"python3 -m crosscheck verify {pack_dir}",
    }


def verify_pack(pack_dir):
    """Verify every claim of a pack and return the full report dict."""
    pack = Pack(pack_dir)
    claims = load_claims(pack)
    results = [check_claim(pack, claim) for claim in claims]
    results = apply_dependencies(claims, results)
    pack_sha = pack_sha256(pack)
    return {
        "schema": "crosscheck.verify/0.1",
        "tool": "crosscheck verify",
        "pack_sha256": pack_sha,
        "summary": summarize(results),
        "results": results,
        "receipt": receipt(pack_dir, pack_sha),
    }


def format_line(item):
    """One terminal line per result; failures show expected and actual."""
    mark = MARKS.get(item["verdict"], "?")
    line = f"{mark} {item['id'] or '-'} {item['kind'] or '-'} {item['verdict']}"
    evidence = item["evidence"]
    if item["verdict"] == OBSERVED:
        line += f"  actual={evidence.get('actual')!r}"
        if item["detail"]:
            line += f"  ({item['detail']})"
    elif item["verdict"] == INVALIDATED:
        line += f"  was {item.get('verdict_before_invalidation')}"
        if item["detail"]:
            line += f"  ({item['detail']})"
    elif item["verdict"] != VERIFIED:
        line += (f"  expected={evidence.get('expected')!r}"
                 f" actual={evidence.get('actual')!r}")
        if item["detail"]:
            line += f"  ({item['detail']})"
    return line


def format_summary(summary):
    """One line with the verdict counts; the two v0.2 counts appear only when non-zero."""
    line = (f"{summary['verified']}/{summary['total']} VERIFIED"
            f", {summary['refuted']} REFUTED, {summary['unverifiable']} UNVERIFIABLE"
            f", {summary['invalid']} INVALID")
    for key, name in (("invalidated", "INVALIDATED"), ("observed", "OBSERVED")):
        if summary.get(key):
            line += f", {summary[key]} {name}"
    return line
