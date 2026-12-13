"""heuristic-baseline: four rule programs, **not an AI** (SPEC_V01 §5, H3/H4 in v0.2).

H1  causal wording in ``report.md`` that is not hedged as correlation
H2  direction signs: ``asserts_direction`` and the report line against the data
H3  group names: the report against ``data/samples.csv``, and whether every
    directional sentence attributes its direction to the same group
H4  units: the same metric written with two different units

The output always carries ``"is_ai": false`` so the result is never read as a
model's opinion.
"""

import csv
import re

from .pack import Pack, PackError, load_claims
from .verify import check_claim

TOOL = "heuristic-baseline"
WARN = "warn"
ERROR = "error"

CAUSAL_PATTERNS = (
    r"导致",
    r"引起",
    r"造成",
    r"证明了?",
    r"证实",
    r"因此.{0,6}(?:使|导致)",
    r"\bcauses?\b",
    r"\bcaused by\b",
    r"\bleads? to\b",
    r"\bproves?\b",
    r"\bresults? in\b",
)
CAUSAL_RE = re.compile("|".join(CAUSAL_PATTERNS), re.IGNORECASE)
CORRELATION_RE = re.compile(r"相关|关联|associated|correlat", re.IGNORECASE)

UP_WORDS = ("上调", "升高", "增加", "higher", "increase", "up")
DOWN_WORDS = ("下调", "降低", "减少", "lower", "decrease", "down")


def _word_re(words):
    """Chinese words match as substrings, English words on word boundaries.

    Word boundaries keep ``group`` from counting as ``up`` and ``download``
    from counting as ``down``.
    """
    parts = [re.escape(w) if not w.isascii() else rf"\b{re.escape(w)}\b" for w in words]
    return re.compile("|".join(parts), re.IGNORECASE)


UP_RE = _word_re(UP_WORDS)
DOWN_RE = _word_re(DOWN_WORDS)

GROUP_RE = re.compile(r"([A-Za-z0-9_]{1,12})\s*组")
# Longest alternatives first so that "mmol" is not read as "m" and "μg" not as "g".
UNIT_WORDS = ("μmol", "mmol", "小时", "分钟", "μg", "ug", "ng", "pg", "mg", "kg", "ml", "mL",
              "mm", "cm", "例", "个", "次", "倍", "天", "秒", "%", "g", "L", "m")
NUMBER_UNIT_RE = re.compile(
    r"(?P<num>[-+]?\d[\d,]*\.?\d*)\s*(?P<unit>" + "|".join(re.escape(w) for w in UNIT_WORDS) + r")?"
)
ASCII_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_.\-]*")
DIGIT_RE = re.compile(r"[\d.]+")
# Characters that connect a metric name to its number and carry no meaning of their own.
CONNECTOR_CHARS = "为是=＝:：约达共有，,、；;（()）的 \t　"


def finding(rule, claim_id, line, severity, message):
    """One finding record in the shape SPEC_V01 §5 lists."""
    return {"rule": rule, "claim_id": claim_id, "line": line, "severity": severity,
            "message": message}


def parse_locator(locator):
    """Return ``(file, line)`` from ``"file#L12"``; ``(None, None)`` when unusable."""
    if not isinstance(locator, str) or "#L" not in locator:
        return None, None
    file_part, _, line_part = locator.partition("#L")
    if not file_part or not line_part.isdigit():
        return None, None
    return file_part, int(line_part)


def scan_causal_wording(lines):
    """H1: lines that assert causation without any correlation wording."""
    findings = []
    for number, text in enumerate(lines, start=1):
        match = CAUSAL_RE.search(text)
        if not match or CORRELATION_RE.search(text):
            continue
        findings.append(finding(
            "H1", None, number, WARN,
            f"causal wording {match.group(0)!r} on a line without correlation wording",
        ))
    return findings


def actual_direction(pack, claim):
    """Sign of the cell a ``csv_cell`` claim points at: up, down, flat or None."""
    actual = check_claim(pack, claim)["evidence"].get("actual")
    if not isinstance(actual, (int, float)) or isinstance(actual, bool):
        return None
    if actual > 0:
        return "up"
    if actual < 0:
        return "down"
    return "flat"


def check_direction(pack, claim, line_text):
    """H2: compare ``asserts_direction`` and the report line with the data's sign."""
    asserts = claim.get("asserts_direction")
    if claim.get("kind") != "csv_cell" or asserts not in ("up", "down"):
        return []
    actual_dir = actual_direction(pack, claim)
    if actual_dir is None:
        return []
    _, line = parse_locator(claim.get("locator"))
    findings = []
    if actual_dir != asserts:
        findings.append(finding(
            "H2", claim.get("id"), line, ERROR,
            f"asserts_direction={asserts} but the cell value is {actual_dir}",
        ))
    if actual_dir == "flat" or line_text is None:
        return findings
    opposite, correct = (DOWN_RE, UP_RE) if actual_dir == "up" else (UP_RE, DOWN_RE)
    if opposite.search(line_text) and not correct.search(line_text):
        findings.append(finding(
            "H2", claim.get("id"), line, ERROR,
            f"the cited line says the opposite direction of the data ({actual_dir})",
        ))
    return findings


def _locator_text(pack, cache, locator):
    """Text of the line a locator points at, or ``None``."""
    file_part, line = parse_locator(locator)
    if file_part is None:
        return None
    if file_part not in cache:
        try:
            cache[file_part] = pack.read_text(file_part).splitlines()
        except (OSError, UnicodeDecodeError, PackError):
            cache[file_part] = []
    lines = cache[file_part]
    return lines[line - 1] if 1 <= line <= len(lines) else None


def group_names(text):
    """Group tokens written as ``<name> 组`` in one line."""
    return [match.group(1) for match in GROUP_RE.finditer(text)]


def data_groups(pack):
    """The group values of ``data/samples.csv``; ``None`` when it has no group column."""
    try:
        header, rows = pack.read_csv("data/samples.csv")
    except (OSError, UnicodeDecodeError, csv.Error, PackError):
        return None
    if "group" not in header:
        return None
    return {row.get("group") for row in rows if row.get("group")}


def _metric(prefix):
    """The metric name in front of a number: identifiers and digits removed."""
    text = ASCII_TOKEN_RE.sub(" ", prefix)
    text = DIGIT_RE.sub(" ", text)
    text = text.strip(CONNECTOR_CHARS)
    return re.sub(r"\s+", " ", text).strip()


def extract_number_units(line):
    """Return ``(metric, number, unit, start, end)`` for every number on a line.

    ``unit`` is ``""`` when nothing in ``UNIT_WORDS`` follows the number, and
    ``metric`` is ``""`` when the text in front of the number carries no name
    (for example the ``2`` inside ``log2FC``).
    """
    found = []
    for match in NUMBER_UNIT_RE.finditer(line):
        found.append((_metric(line[:match.start()]), match.group("num"),
                      match.group("unit") or "", match.start("num"), match.end("num")))
    return found


def check_group_names(pack, report_lines, claim_at_line):
    """H3a: group names in the report against the group column of the data."""
    known = data_groups(pack)
    if not known:
        return []
    findings = []
    mentioned = set()
    for number, text in enumerate(report_lines, start=1):
        for name in group_names(text):
            mentioned.add(name)
            if name not in known:
                findings.append(finding(
                    "H3", claim_at_line.get(number), number, WARN,
                    f"group {name!r} is not in data/samples.csv",
                ))
    missing = sorted(known - mentioned)
    if missing and mentioned:
        findings.append(finding(
            "H3", None, None, WARN,
            f"data/samples.csv has group(s) {', '.join(missing)} the report never mentions",
        ))
    return findings


def check_group_attribution(pack, claims, cache):
    """H3b: directional sentences must attribute the direction to the same group."""
    entries = []
    for claim in claims:
        if not isinstance(claim, dict) or claim.get("asserts_direction") not in ("up", "down"):
            continue
        text = _locator_text(pack, cache, claim.get("locator"))
        _, line = parse_locator(claim.get("locator"))
        if text is None or line is None:
            continue
        names = sorted(set(group_names(text)))
        if len(names) == 1:
            entries.append((claim.get("id"), line, names[0]))
    groups = {group for _, _, group in entries}
    if len(groups) < 2:
        return []
    findings = []
    for claim_id, line, group in entries:
        others = ", ".join(sorted(groups - {group}))
        findings.append(finding(
            "H3", claim_id, line, WARN,
            f"this sentence attributes the direction to group {group!r}, "
            f"while other directional sentences use {others}",
        ))
    return findings


def check_units(report_lines, claim_at_line):
    """H4: the same metric written with two different units."""
    per_metric = {}
    for number, text in enumerate(report_lines, start=1):
        for metric, _number, unit, _start, _end in extract_number_units(text):
            if not metric or not unit:
                continue
            per_metric.setdefault(metric, {}).setdefault(unit, set()).add(number)
    findings = []
    for metric, units in sorted(per_metric.items()):
        if len(units) < 2:
            continue
        listed = ", ".join(sorted(units))
        for number in sorted({n for numbers in units.values() for n in numbers}):
            findings.append(finding(
                "H4", claim_at_line.get(number), number, WARN,
                f"metric {metric!r} is written with different units in the report: {listed}",
            ))
    return findings


def run_heuristics(pack_dir):
    """Run H1 to H4 over a pack and return the report dict."""
    pack = Pack(pack_dir)
    claims = load_claims(pack)
    try:
        report_lines = pack.read_text("report.md").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise PackError(f"cannot read report.md: {exc}") from exc

    claim_at_line = {}
    for claim in claims:
        file_part, line = parse_locator(claim.get("locator") if isinstance(claim, dict) else None)
        if file_part == "report.md" and line is not None:
            claim_at_line.setdefault(line, claim.get("id"))

    findings = scan_causal_wording(report_lines)
    for item in findings:
        item["claim_id"] = claim_at_line.get(item["line"])

    cache = {"report.md": report_lines}
    for claim in claims:
        if not isinstance(claim, dict):
            continue
        line_text = _locator_text(pack, cache, claim.get("locator"))
        findings.extend(check_direction(pack, claim, line_text))

    findings.extend(check_group_names(pack, report_lines, claim_at_line))
    findings.extend(check_group_attribution(pack, claims, cache))
    findings.extend(check_units(report_lines, claim_at_line))

    return {"tool": TOOL, "is_ai": False, "findings": findings}


def exit_code(findings):
    """1 with any error, 2 with only warnings, 0 with no finding."""
    if any(item["severity"] == ERROR for item in findings):
        return 1
    if findings:
        return 2
    return 0


def format_finding(item):
    """One terminal line per finding."""
    claim = item["claim_id"] or "-"
    where = f"line {item['line']}" if item["line"] is not None else "report"
    return f"{item['rule']} {claim} {where} {item['severity']}: {item['message']}"
