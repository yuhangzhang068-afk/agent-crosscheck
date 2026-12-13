"""Implanted-error benchmark (SPEC_V01 §7, two more error types in v0.2).

Clean synthetic packs get one known error implanted each; both tools then run on
every pack and are scored against the recorded truth. The numbers in the README
and ``docs/BENCHMARK.md`` come from this module, never from estimates.
"""

import hashlib
import importlib.util
import json
import random
import re
import shutil
from pathlib import Path

from .heuristic import data_groups, extract_number_units, group_names, run_heuristics
from .pack import Pack, PackError
from .stats import wilson_upper
from .verify import VERIFIED, verify_pack

ERROR_TYPES = (
    "number_changed",
    "sample_n_wrong",
    "direction_flipped",
    "missing_reference",
    "unsupported_causal",
    "group_swap",
    "unit_mismatch",
)
AI_REVIEWER = "score a reviewer's report with `crosscheck score-review`"
NUMBER_RE = re.compile(r"[-+]?\d[\d,]*\.?\d*")
ROOT = Path(__file__).resolve().parents[1]
# Two units that do not belong to the same quantity, written on two lines of one metric.
UNIT_PAIRS = (("mg", "g"), ("ml", "L"), ("mm", "cm"), ("μg", "mg"))


class BenchError(Exception):
    """An injection could not be applied to a pack."""


def load_make_pack():
    """Import ``examples/synth_omics/make_pack.py`` by path."""
    spec = importlib.util.spec_from_file_location(
        "make_pack", ROOT / "examples" / "synth_omics" / "make_pack.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _rng(seed, *parts):
    """Deterministic RNG for one injection, independent of Python's str seeding."""
    key = ":".join([str(seed)] + [str(part) for part in parts])
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    return random.Random(int(digest, 16))


def _read_claims(pack_dir):
    data = json.loads((Path(pack_dir) / "claims.json").read_text(encoding="utf-8"))
    return data["claims"]


def _write_claims(pack_dir, claims):
    path = Path(pack_dir) / "claims.json"
    path.write_text(json.dumps({"schema": "crosscheck.claims/0.1", "claims": claims},
                               ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _report_lines(pack_dir):
    return (Path(pack_dir) / "report.md").read_text(encoding="utf-8").splitlines()


def _write_report_lines(pack_dir, lines):
    (Path(pack_dir) / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _locator_line(claim):
    """Line number of a claim's locator, or ``None``."""
    locator = claim.get("locator")
    if not isinstance(locator, str) or "#L" not in locator:
        return None
    file_part, _, line_part = locator.partition("#L")
    return int(line_part) if file_part == "report.md" and line_part.isdigit() else None


def _matching_token(quote, value, tol):
    """The numeric token in ``quote`` that equals ``value`` within ``tol``."""
    for token in NUMBER_RE.findall(quote):
        if abs(float(token.replace(",", "")) - float(value)) <= tol:
            return token
    return None


def _mutate_number(token, rng):
    """Scale the number by 1.1–1.5 (same decimals) or swap two adjacent digits."""
    for _ in range(10):
        if rng.random() < 0.5:
            decimals = len(token.split(".")[1]) if "." in token else 0
            sign = -1.0 if token.startswith("-") else 1.0
            scaled = abs(float(token)) * rng.uniform(1.1, 1.5)
            candidate = f"{sign * scaled:.{decimals}f}"
        else:
            digits = list(token)
            spots = [i for i in range(len(digits) - 1)
                     if digits[i].isdigit() and digits[i + 1].isdigit()
                     and digits[i] != digits[i + 1]]
            if not spots:
                continue
            i = rng.choice(spots)
            digits[i], digits[i + 1] = digits[i + 1], digits[i]
            candidate = "".join(digits)
        if candidate != token and float(candidate) != float(token):
            return candidate
    raise BenchError(f"could not mutate the number {token!r}")


def inject_number_changed(pack_dir, rng):
    """Change the number inside a ``text_number`` quote in the report; claims untouched."""
    claims = _read_claims(pack_dir)
    candidates = [c for c in claims if c.get("kind") == "text_number"]
    if not candidates:
        raise BenchError("pack has no text_number claim")
    claim = rng.choice(candidates)
    params = claim["params"]
    token = _matching_token(params["quote"], params["value"], params.get("tol", 0))
    if token is None:
        raise BenchError(f"no number in quote {params['quote']!r} matches {params['value']}")
    new_quote = params["quote"].replace(token, _mutate_number(token, rng), 1)
    path = Path(pack_dir) / "report.md"
    text = path.read_text(encoding="utf-8")
    if params["quote"] not in text:
        raise BenchError(f"quote {params['quote']!r} not found in report.md")
    path.write_text(text.replace(params["quote"], new_quote, 1), encoding="utf-8")
    return {"claim_id": claim["id"], "line": _locator_line(claim)}


def inject_sample_n_wrong(pack_dir, rng):
    """Change a ``sample_n`` expectation and the matching number in the report."""
    claims = _read_claims(pack_dir)
    candidates = [c for c in claims if c.get("kind") == "sample_n"]
    if not candidates:
        raise BenchError("pack has no sample_n claim")
    claim = rng.choice(candidates)
    old = claim["params"]["expected"]
    delta = rng.randint(1, 3) * rng.choice((-1, 1))
    new = old + delta if old + delta >= 0 else old + abs(delta)
    line_no = _locator_line(claim)
    lines = _report_lines(pack_dir)
    if line_no is None or not 1 <= line_no <= len(lines):
        raise BenchError(f"claim {claim['id']} has no usable locator")
    text = lines[line_no - 1]
    group = (claim["params"].get("where") or {}).get("group")
    number = rf"(?<!\d){old}(?!\d)"
    if group and re.search(rf"{re.escape(group)}\s*组\s*{number}", text):
        pattern = rf"({re.escape(group)}\s*组\s*){number}"
        new_text = re.sub(pattern, lambda m: f"{m.group(1)}{new}", text, count=1)
    elif re.search(number, text):
        new_text = re.sub(number, str(new), text, count=1)
    else:
        raise BenchError(f"number {old} not found on report line {line_no}")
    lines[line_no - 1] = new_text
    _write_report_lines(pack_dir, lines)

    claim["params"]["expected"] = new
    for other in claims:  # keep the producer's own text claims self-consistent
        if other.get("kind") != "text_number" or _locator_line(other) != line_no:
            continue
        quote = other["params"].get("quote", "")
        if re.search(number, quote):
            other["params"]["quote"] = re.sub(number, str(new), quote, count=1)
            other["params"]["value"] = new
    _write_claims(pack_dir, claims)
    return {"claim_id": claim["id"], "line": line_no}


def inject_direction_flipped(pack_dir, rng):
    """Flip the direction word in the report and the claim's ``asserts_direction``."""
    claims = _read_claims(pack_dir)
    candidates = [c for c in claims
                  if c.get("kind") == "csv_cell" and c.get("asserts_direction") in ("up", "down")]
    if not candidates:
        raise BenchError("pack has no directional csv_cell claim")
    claim = rng.choice(candidates)
    old, new = claim["asserts_direction"], ("down" if claim["asserts_direction"] == "up" else "up")
    old_word, new_word = ("上调", "下调") if old == "up" else ("下调", "上调")
    line_no = _locator_line(claim)
    lines = _report_lines(pack_dir)
    if line_no is None or not 1 <= line_no <= len(lines):
        raise BenchError(f"claim {claim['id']} has no usable locator")
    if old_word not in lines[line_no - 1]:
        raise BenchError(f"direction word {old_word!r} not on report line {line_no}")
    lines[line_no - 1] = lines[line_no - 1].replace(old_word, new_word, 1)
    _write_report_lines(pack_dir, lines)
    claim["asserts_direction"] = new
    _write_claims(pack_dir, claims)
    return {"claim_id": claim["id"], "line": line_no}


def inject_missing_reference(pack_dir, rng):
    """Point a claim at a file or column that does not exist."""
    claims = _read_claims(pack_dir)
    candidates = [c for c in claims
                  if isinstance(c.get("params"), dict) and c["params"].get("file")]
    if not candidates:
        raise BenchError("pack has no claim with a file reference")
    claim = rng.choice(candidates)
    params = claim["params"]
    if "column" in params and rng.random() < 0.5:
        params["column"] = f"{params['column']}_missing"
    else:
        params["file"] = f"data/missing_{claim['id']}.csv"
    _write_claims(pack_dir, claims)
    return {"claim_id": claim["id"], "line": _locator_line(claim)}


def inject_unsupported_causal(pack_dir, rng):
    """Turn "与……相关/关联" into "导致……" on one report line."""
    lines = _report_lines(pack_dir)
    pattern = re.compile(r"与(.{1,20}?)(?:相关|关联)")
    candidates = [i for i, text in enumerate(lines, start=1) if pattern.search(text)]
    if not candidates:
        raise BenchError("report has no 与……相关/关联 phrase")
    line_no = rng.choice(candidates)
    lines[line_no - 1] = pattern.sub(lambda m: f"导致{m.group(1)}", lines[line_no - 1])
    _write_report_lines(pack_dir, lines)
    claim_id = next((c["id"] for c in _read_claims(pack_dir) if _locator_line(c) == line_no), None)
    return {"claim_id": claim_id, "line": line_no}


def inject_group_swap(pack_dir, rng):
    """Swap the two group names on one report line that names exactly one group.

    The data is untouched, so every value claim still verifies; what changed is
    which group the sentence attributes the direction to.
    """
    pack = Pack(pack_dir)
    groups = data_groups(pack)
    if not groups or len(groups) != 2:
        raise BenchError("group_swap needs exactly two groups in data/samples.csv")
    first, second = sorted(groups)
    claims = _read_claims(pack_dir)
    directional_lines = {
        _locator_line(claim) for claim in claims
        if claim.get("asserts_direction") in ("up", "down")
    }
    lines = _report_lines(pack_dir)
    candidates = []
    for number, text in enumerate(lines, start=1):
        named = set(group_names(text))
        if len(named) == 1 and named <= groups:
            candidates.append((number, number in directional_lines))
    if not candidates:
        raise BenchError("report has no line that names exactly one group")
    preferred = [number for number, is_directional in candidates if is_directional]
    line_no = rng.choice(preferred or [number for number, _ in candidates])

    pattern = re.compile(r"(?<![A-Za-z0-9_])(" + "|".join(re.escape(g) for g in (first, second))
                         + r")(\s*组)")
    swapped = pattern.sub(
        lambda m: f"{second if m.group(1) == first else first}{m.group(2)}",
        lines[line_no - 1],
    )
    if swapped == lines[line_no - 1]:
        raise BenchError(f"no group name to swap on report line {line_no}")
    lines[line_no - 1] = swapped
    _write_report_lines(pack_dir, lines)
    claim_id = next((c["id"] for c in claims if _locator_line(c) == line_no), None)
    return {"claim_id": claim_id, "line": line_no}


def inject_unit_mismatch(pack_dir, rng):
    """Write two different units on two lines that state the same metric.

    The numbers stay as they are, so every value claim still verifies; only the
    unit next to them becomes inconsistent between the two lines.
    """
    lines = _report_lines(pack_dir)
    per_metric = {}
    for number, text in enumerate(lines, start=1):
        for metric, _number, unit, start, end in extract_number_units(text):
            if metric and not unit:
                per_metric.setdefault(metric, {}).setdefault(number, (start, end))
    usable = {metric: spots for metric, spots in per_metric.items() if len(spots) >= 2}
    if not usable:
        raise BenchError("report has no metric stated on two lines without a unit")
    metric = rng.choice(sorted(usable))
    chosen = sorted(rng.sample(sorted(usable[metric]), 2))
    first_unit, second_unit = rng.choice(UNIT_PAIRS)
    for number, unit in zip(chosen, (first_unit, second_unit)):
        start, end = usable[metric][number]
        lines[number - 1] = lines[number - 1][:end] + f" {unit}" + lines[number - 1][end:]
    _write_report_lines(pack_dir, lines)
    claim_id = next((c["id"] for c in _read_claims(pack_dir)
                     if _locator_line(c) == chosen[0]), None)
    return {"claim_id": claim_id, "line": chosen[0]}


INJECTORS = {
    "number_changed": inject_number_changed,
    "sample_n_wrong": inject_sample_n_wrong,
    "direction_flipped": inject_direction_flipped,
    "missing_reference": inject_missing_reference,
    "unsupported_causal": inject_unsupported_causal,
    "group_swap": inject_group_swap,
    "unit_mismatch": inject_unit_mismatch,
}


def build_packs(out_dir, seed, n):
    """Write ``n`` clean packs and ``len(ERROR_TYPES) * n`` injected packs.

    Returns ``(clean, truth)``; every truth entry names the case directory, the
    error type, the altered claim and the altered report line.
    """
    out = Path(out_dir)
    for name in ("clean", "injected"):
        if (out / name).exists():
            shutil.rmtree(out / name)
    make_pack = load_make_pack()
    clean, truth = [], []
    for index in range(n):
        pack_seed = seed + index
        clean_dir = out / "clean" / f"seed_{pack_seed}"
        make_pack.build_pack(pack_seed, clean_dir)
        clean.append(clean_dir)
    for error_type in ERROR_TYPES:
        for index in range(n):
            case = f"{error_type}_{index:02d}"
            target = out / "injected" / case
            shutil.copytree(clean[index], target)
            injected = INJECTORS[error_type](target, _rng(seed, error_type, index))
            truth.append({"case": case, "error_type": error_type,
                          "claim_id": injected["claim_id"], "line": injected["line"]})
    return clean, truth


def score_case(pack_dir, truth):
    """Run both tools on one injected pack and score them against the truth."""
    verify_report = verify_pack(pack_dir)
    heuristic_report = run_heuristics(pack_dir)
    claim_id, line = truth.get("claim_id"), truth.get("line")
    result = next((r for r in verify_report["results"] if r["id"] == claim_id), None)
    if result is None:
        verify_detected = any(r["verdict"] != VERIFIED for r in verify_report["results"])
        false_verified = False
    else:
        verify_detected = result["verdict"] != VERIFIED
        false_verified = result["verdict"] == VERIFIED
    heuristic_detected = any(
        (claim_id is not None and f["claim_id"] == claim_id) or (line is not None and f["line"] == line)
        for f in heuristic_report["findings"]
    )
    return {"verify_detected": verify_detected, "heuristic_detected": heuristic_detected,
            "false_verified": false_verified}


def score_clean(pack_dir):
    """Count non-VERIFIED results and heuristic findings on a clean pack."""
    verify_report = verify_pack(pack_dir)
    heuristic_report = run_heuristics(pack_dir)
    return {
        "results": len(verify_report["results"]),
        "verify_non_verified": sum(1 for r in verify_report["results"] if r["verdict"] != VERIFIED),
        "heuristic_findings": len(heuristic_report["findings"]),
    }


def run_bench(seed, n, out_dir):
    """Build the packs, score both tools and return the report dict."""
    if n < 1:
        raise BenchError("n must be at least 1")
    clean, truth = build_packs(out_dir, seed, n)
    rows = []
    false_verified = 0
    for error_type in ERROR_TYPES:
        cases = [t for t in truth if t["error_type"] == error_type]
        scores = [score_case(Path(out_dir) / "injected" / t["case"], t) for t in cases]
        row = {
            "error_type": error_type,
            "injected": len(cases),
            "verify_detected": sum(s["verify_detected"] for s in scores),
            "heuristic_detected": sum(s["heuristic_detected"] for s in scores),
            "verify_false_verified": sum(s["false_verified"] for s in scores),
        }
        false_verified += row["verify_false_verified"]
        rows.append(row)

    clean_scores = [score_clean(pack_dir) for pack_dir in clean]
    injected_total = len(truth)
    report = {
        "schema": "crosscheck.bench/0.1",
        "command": f"python3 -m crosscheck bench --seed {seed} --n {n} --out {out_dir}",
        "seed": seed,
        "n": n,
        "clean_packs": len(clean),
        "injected_packs": injected_total,
        "rows": rows,
        "clean": {
            "packs": len(clean_scores),
            "verify_results": sum(s["results"] for s in clean_scores),
            "verify_non_verified": sum(s["verify_non_verified"] for s in clean_scores),
            "heuristic_findings": sum(s["heuristic_findings"] for s in clean_scores),
        },
        "false_verified": {
            "k": false_verified,
            "n": injected_total,
            "wilson_upper_95": wilson_upper(false_verified, injected_total),
        },
        "ai_reviewer": AI_REVIEWER,
    }
    out = Path(out_dir)
    (out / "truth.json").write_text(
        json.dumps(truth, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "bench_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def format_table(report):
    """The terminal table: one row per error type plus the clean-pack and safety lines."""
    lines = [
        f"crosscheck bench  seed={report['seed']}  n={report['n']}  "
        f"({report['injected_packs']} injected packs, {report['clean_packs']} clean packs)",
        "",
        f"{'error_type':<20}{'injected':>9}{'verify':>10}{'heuristic':>12}{'false_VERIFIED':>16}",
    ]
    for row in report["rows"]:
        lines.append(
            f"{row['error_type']:<20}{row['injected']:>9}"
            f"{str(row['verify_detected']) + '/' + str(row['injected']):>10}"
            f"{str(row['heuristic_detected']) + '/' + str(row['injected']):>12}"
            f"{row['verify_false_verified']:>16}"
        )
    lines.append(
        f"{'ai_reviewer (Codex)':<20}{'-':>9}{'n/a':>10}{'n/a':>12}{'-':>16}"
    )
    clean = report["clean"]
    lines += [
        "",
        f"n/a = not measured by this command; {AI_REVIEWER} (it calls no model, so this row has no numbers)",
        f"clean packs: verify non-VERIFIED {clean['verify_non_verified']}/{clean['verify_results']} results, "
        f"heuristic findings {clean['heuristic_findings']}",
    ]
    fv = report["false_verified"]
    lines.append(
        f"false VERIFIED (verify accepted the injected claim): {fv['k']}/{fv['n']}  "
        f"95% Wilson upper bound {fv['wilson_upper_95']:.4f}"
    )
    return "\n".join(lines)
