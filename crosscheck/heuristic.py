"""heuristic-baseline: two rule programs, **not an AI** (SPEC_V01 §5).

H1  causal wording in ``report.md`` that is not hedged as correlation
H2  direction signs: ``asserts_direction`` and the report line against the data

The output always carries ``"is_ai": false`` so the result is never read as a
model's opinion.
"""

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


def run_heuristics(pack_dir):
    """Run H1 and H2 over a pack and return the report dict."""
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
    return f"{item['rule']} {claim} line {item['line']} {item['severity']}: {item['message']}"
