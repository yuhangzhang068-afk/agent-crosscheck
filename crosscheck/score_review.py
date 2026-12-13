"""Score an external review report against the benchmark truth (v0.2).

``crosscheck score-review <review_report.json> --truth <bench_out>/truth.json``
reads review reports that already exist — **this module never calls a model** —
and scores them the way ``bench`` scores the two programs: per error type, how
many implanted errors the reviewer caught, how many it accepted (false accept),
and how many findings it raised on clean packs.

Matching a report to a case
    A report names the pack it reviewed with ``pack_sha256``, the value
    ``crosscheck verify`` prints. The case index is rebuilt from ``truth.json``
    and the pack directories next to it, so a report is matched by content, not
    by file name.

Crediting a catch
    A case counts as caught when one finding has verdict ``refuted`` or
    ``unverifiable`` **and** points at the implanted error: the same ``claim_id``,
    or the same report ``line``. A finding with neither a claim id nor a line
    cannot be credited and is counted as unmatched, never as a catch.

The file may hold one report object or a JSON array of report objects; every
report must conform to ``schemas/review_report.schema.json``.
"""

import json
from pathlib import Path

from .ledger import validate_report
from .pack import Pack, PackError, pack_sha256
from .stats import wilson_upper

SCORE_SCHEMA = "crosscheck.score_review/0.1"
# A finding with one of these verdicts is the reviewer saying "this is not right".
CATCHING = ("refuted", "unverifiable")
NOTE = ("no model was called: this scores report files that already exist")


class ScoreError(Exception):
    """The truth file, the benchmark output or a report file cannot be used."""


def load_reports(path):
    """Return ``(reports, errors)`` for one report object or a list of them."""
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ScoreError(f"cannot read report: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return [], [f"report is not valid JSON: {exc.msg}"]
    many = isinstance(data, list)
    reports = data if many else [data]
    errors = []
    for index, report in enumerate(reports):
        label = f"report[{index}]" if many else "report"
        errors.extend(f"{label}: {error}" for error in validate_report(report))
    return reports, errors


def load_truth(path):
    """Return the truth list of a bench run; raises :class:`ScoreError`."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise ScoreError(f"cannot read truth file: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ScoreError(f"truth file is not valid JSON: {exc.msg}") from exc
    if not isinstance(data, list) or not data:
        raise ScoreError("truth.json must be a non-empty list of cases")
    for entry in data:
        if not isinstance(entry, dict) or not isinstance(entry.get("case"), str):
            raise ScoreError("every truth entry needs a string 'case'")
        if not isinstance(entry.get("error_type"), str):
            raise ScoreError(f"truth entry {entry['case']} needs an 'error_type'")
    return data


def index_cases(truth_path):
    """Return ``(injected, clean)``: pack sha256 -> truth entry / directory name."""
    truth_path = Path(truth_path)
    root = truth_path.parent
    truth = load_truth(truth_path)
    injected = {}
    for entry in truth:
        pack_dir = root / "injected" / entry["case"]
        try:
            injected[pack_sha256(Pack(pack_dir))] = entry
        except PackError as exc:
            raise ScoreError(f"cannot read injected pack {entry['case']}: {exc}") from exc
    clean_root = root / "clean"
    if not clean_root.is_dir():
        raise ScoreError("no clean packs next to the truth file")
    clean = {}
    for pack_dir in sorted(path for path in clean_root.iterdir() if path.is_dir()):
        try:
            clean[pack_sha256(Pack(pack_dir))] = pack_dir.name
        except PackError as exc:
            raise ScoreError(f"cannot read clean pack {pack_dir.name}: {exc}") from exc
    return truth, injected, clean


def _points_at(finding, entry):
    """True when a finding names the implanted claim or the implanted report line."""
    claim_id, line = entry.get("claim_id"), entry.get("line")
    if finding.get("claim_id") is not None and claim_id is not None:
        if finding["claim_id"] == claim_id:
            return True
    if finding.get("line") is not None and line is not None:
        if finding["line"] == line:
            return True
    return False


def _uncreditable(finding):
    """True when a finding has neither a claim id nor a line to match on."""
    return finding.get("claim_id") is None and finding.get("line") is None


def score_review(report_path, truth_path):
    """Score report files against a bench run; returns ``(report, errors)``.

    ``errors`` is non-empty when a report does not conform to the schema, and
    then nothing is scored.
    """
    reports, errors = load_reports(report_path)
    if errors:
        return None, errors
    truth, injected, clean = index_cases(truth_path)

    seen = set()
    caught_by_case = {}
    clean_seen = {}
    reviewers = []
    unmatched_reports = duplicate_reports = unmatched_findings = 0
    for report in reports:
        who = f"{report['reviewer']['id']}/{report['reviewer']['model']}"
        if who not in reviewers:
            reviewers.append(who)
        digest = report["pack_sha256"]
        findings = report.get("findings") or []
        if digest in injected:
            if digest in seen:
                duplicate_reports += 1
                continue
            seen.add(digest)
            entry = injected[digest]
            unmatched_findings += sum(1 for item in findings if _uncreditable(item))
            caught_by_case[entry["case"]] = any(
                item.get("verdict") in CATCHING and _points_at(item, entry)
                for item in findings
            )
        elif digest in clean:
            if digest in seen:
                duplicate_reports += 1
                continue
            seen.add(digest)
            counts = {"findings": len(findings), "refuted": 0, "unverifiable": 0,
                      "supported": 0}
            for item in findings:
                verdict = item.get("verdict")
                if verdict in counts:
                    counts[verdict] += 1
            clean_seen[clean[digest]] = counts
        else:
            unmatched_reports += 1

    error_types = []
    for entry in truth:
        if entry["error_type"] not in error_types:
            error_types.append(entry["error_type"])
    rows = []
    for error_type in error_types:
        cases = [entry for entry in truth if entry["error_type"] == error_type]
        reviewed = [entry for entry in cases if entry["case"] in caught_by_case]
        caught = sum(1 for entry in reviewed if caught_by_case[entry["case"]])
        rows.append({
            "error_type": error_type,
            "injected": len(cases),
            "reviewed": len(reviewed),
            "caught": caught,
            "false_accept": len(reviewed) - caught,
        })

    reviewed_total = sum(row["reviewed"] for row in rows)
    false_accept = sum(row["false_accept"] for row in rows)
    clean_counts = {
        "packs": len(clean),
        "reviewed": len(clean_seen),
        "findings": sum(item["findings"] for item in clean_seen.values()),
        "refuted": sum(item["refuted"] for item in clean_seen.values()),
        "unverifiable": sum(item["unverifiable"] for item in clean_seen.values()),
        "supported": sum(item["supported"] for item in clean_seen.values()),
    }
    clean_counts["false_positives"] = clean_counts["refuted"]
    report = {
        "schema": SCORE_SCHEMA,
        "command": f"python3 -m crosscheck score-review {report_path} --truth {truth_path}",
        "reviewers": reviewers,
        "reports": len(reports),
        "injected_cases": len(truth),
        "reviewed_cases": reviewed_total,
        "unreviewed_cases": len(truth) - reviewed_total,
        "rows": rows,
        "clean": clean_counts,
        "false_accept": {
            "k": false_accept,
            "n": reviewed_total,
            "wilson_upper_95": (wilson_upper(false_accept, reviewed_total)
                                if reviewed_total else None),
        },
        "unmatched_reports": unmatched_reports,
        "duplicate_reports": duplicate_reports,
        "unmatched_findings": unmatched_findings,
        "note": NOTE,
    }
    return report, []


def format_table(report):
    """The terminal table: one row per error type, in the shape ``bench`` prints."""
    lines = [
        f"crosscheck score-review  reviewer={', '.join(report['reviewers']) or '-'}  "
        f"({report['injected_cases']} injected cases, {report['reviewed_cases']} reviewed, "
        f"{report['clean']['packs']} clean packs)",
        "",
        f"{'error_type':<20}{'injected':>9}{'reviewer':>11}{'false_accept':>14}",
    ]
    for row in report["rows"]:
        lines.append(
            f"{row['error_type']:<20}{row['injected']:>9}"
            f"{str(row['caught']) + '/' + str(row['reviewed']):>11}"
            f"{row['false_accept']:>14}"
        )
    clean = report["clean"]
    lines += [
        "",
        f"clean packs: reviewer findings {clean['findings']} on "
        f"{clean['reviewed']}/{clean['packs']} pack(s) "
        f"(refuted {clean['refuted']}, unverifiable {clean['unverifiable']})",
    ]
    accept = report["false_accept"]
    bound = ("n/a" if accept["wilson_upper_95"] is None
             else f"{accept['wilson_upper_95']:.4f}")
    lines.append(
        f"false accept (reviewer accepted the injected claim): {accept['k']}/{accept['n']}  "
        f"95% Wilson upper bound {bound}"
    )
    extra = []
    if report["unreviewed_cases"]:
        extra.append(f"{report['unreviewed_cases']} injected case(s) without a report")
    if report["unmatched_reports"]:
        extra.append(f"{report['unmatched_reports']} report(s) for a pack that is not in this run")
    if report["duplicate_reports"]:
        extra.append(f"{report['duplicate_reports']} duplicate report(s) ignored")
    if report["unmatched_findings"]:
        extra.append(f"{report['unmatched_findings']} finding(s) without claim id or line, not credited")
    if extra:
        lines.append("not scored: " + "; ".join(extra))
    lines.append(NOTE)
    return "\n".join(lines)
