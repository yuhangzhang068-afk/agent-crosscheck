"""Append-only ledger of review reports (SPEC_V01 §8, implemented in v0.2).

``ledger append`` validates a review report against
``schemas/review_report.schema.json`` first. A report that does not conform is
reported as invalid and **nothing is written**. A conforming report becomes one
line:

``{"ts", "reviewer_id", "pack_sha256", "report_sha256", "summary"}``

``ledger verify`` re-reads a ledger file and checks every line: valid JSON, all
five fields present, hashes shaped like sha256, timestamp in UTC ISO-8601.

Two limits, stated here so nobody reads more into a ledger than it can carry:

* ``pack_sha256`` is computed from the hashes ``manifest.json`` declares, not
  from the bytes on disk, so it identifies the pack as the producer described
  it. It is therefore a different value from the ``pack_sha256`` in a verify
  report, which covers every file in the directory.
* The line format has no integrity chain, so an edit that keeps the format
  (for example changing one hex digit of a hash to another) is not detectable
  from the ledger alone. Compare ``report_sha256`` with the sha256 of the
  report file to check a specific line.
"""

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .minischema import validate
from .pack import Pack, PackError

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schemas" / "review_report.schema.json"
LEDGER_FIELDS = ("ts", "reviewer_id", "pack_sha256", "report_sha256", "summary")
TS_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")


class LedgerError(Exception):
    """A ledger file, a report file or a pack cannot be used."""


def load_schema():
    """Return the review-report schema; raises :class:`LedgerError` when unreadable."""
    try:
        return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise LedgerError(f"cannot read {SCHEMA_PATH.name}: {exc}") from exc


def ledger_entry_schema():
    """The declared shape of one ledger line (``$defs.ledger_entry``)."""
    entry = load_schema().get("$defs", {}).get("ledger_entry")
    if not isinstance(entry, dict):
        raise LedgerError("review_report.schema.json has no $defs.ledger_entry")
    return entry


def validate_report(report):
    """Return the schema errors of one review report; empty means it conforms."""
    return validate(report, load_schema())


def manifest_pack_sha256(pack_dir):
    """sha256 over the file hashes ``manifest.json`` declares, sorted by path.

    Only the files the manifest names are covered: the same data and report
    give the same value even if an unlisted file was added afterwards.
    """
    try:
        pack = Pack(pack_dir)
    except PackError as exc:
        raise LedgerError(str(exc)) from exc
    try:
        manifest = json.loads(pack.read_text("manifest.json"))
    except FileNotFoundError as exc:
        raise LedgerError("manifest.json not found in pack") from exc
    except json.JSONDecodeError as exc:
        raise LedgerError(f"manifest.json is not valid JSON: {exc}") from exc
    files = manifest.get("files") if isinstance(manifest, dict) else None
    if not isinstance(files, dict) or not files:
        raise LedgerError("manifest.json must contain a non-empty 'files' object")
    entries = []
    for rel in sorted(files):
        digest = files[rel]
        if not isinstance(digest, str) or not digest:
            raise LedgerError(f"manifest entry {rel!r} is not a hash string")
        entries.append(f"{rel} {digest}\n")
    return hashlib.sha256("".join(entries).encode("utf-8")).hexdigest()


def report_sha256(report_path):
    """sha256 of the report file's bytes."""
    try:
        return hashlib.sha256(Path(report_path).read_bytes()).hexdigest()
    except OSError as exc:
        raise LedgerError(f"cannot read report: {exc}") from exc


def summarize(report):
    """One line of verdict counts. Never contains a path."""
    findings = report.get("findings") or []
    counts = {"supported": 0, "refuted": 0, "unverifiable": 0}
    for item in findings:
        verdict = item.get("verdict") if isinstance(item, dict) else None
        if verdict in counts:
            counts[verdict] += 1
    return (f"findings={len(findings)} refuted={counts['refuted']}"
            f" unverifiable={counts['unverifiable']} supported={counts['supported']}")


def utc_now(after=None):
    """A UTC ISO-8601 timestamp, strictly later than ``after`` when given.

    Two appends of the same report must not share a timestamp, so a line that
    would repeat the previous one is moved one microsecond forward.
    """
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    if after:
        try:
            previous = datetime.strptime(after, TS_FORMAT)
        except ValueError:
            previous = None
        if previous is not None and stamp <= previous:
            stamp = previous + timedelta(microseconds=1)
    return stamp.strftime(TS_FORMAT)


def _last_timestamp(ledger_path):
    """The ``ts`` of the last line of an existing ledger, or ``None``."""
    path = Path(ledger_path)
    if not path.is_file():
        return None
    try:
        lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (OSError, UnicodeDecodeError):
        return None
    if not lines:
        return None
    try:
        entry = json.loads(lines[-1])
    except json.JSONDecodeError:
        return None
    ts = entry.get("ts") if isinstance(entry, dict) else None
    return ts if isinstance(ts, str) else None


def append(report_path, pack_dir, ledger_path, ts=None):
    """Validate a report and append one line; returns ``(entry, errors)``.

    ``errors`` is non-empty when the report does not conform, and in that case
    nothing is written. The appended line always carries all five fields and no
    path of the local machine.
    """
    try:
        raw = Path(report_path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise LedgerError(f"cannot read report: {exc}") from exc
    try:
        report = json.loads(raw)
    except json.JSONDecodeError as exc:
        return None, [f"report is not valid JSON: {exc.msg}"]
    errors = validate_report(report)
    if errors:
        return None, errors

    entry = {
        "ts": ts or utc_now(after=_last_timestamp(ledger_path)),
        "reviewer_id": report["reviewer"]["id"],
        "pack_sha256": manifest_pack_sha256(pack_dir),
        "report_sha256": report_sha256(report_path),
        "summary": summarize(report),
    }
    entry_errors = validate(entry, ledger_entry_schema())
    if entry_errors:  # our own line must satisfy the format we declare
        return None, entry_errors

    path = Path(ledger_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry, []


def verify_ledger(ledger_path):
    """Return ``(lines, problems)`` for a ledger file; no problems means it is sound."""
    try:
        text = Path(ledger_path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise LedgerError(f"cannot read ledger: {exc}") from exc
    entry_schema = ledger_entry_schema()
    problems = []
    lines = 0
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            problems.append(f"line {number}: empty line")
            continue
        lines += 1
        try:
            entry = json.loads(line)
        except json.JSONDecodeError as exc:
            problems.append(f"line {number}: not valid JSON ({exc.msg})")
            continue
        for error in validate(entry, entry_schema):
            problems.append(f"line {number}: {error}")
        if isinstance(entry, dict):
            missing = [name for name in LEDGER_FIELDS if name not in entry]
            if missing:
                problems.append(f"line {number}: missing field(s): {', '.join(missing)}")
            ts = entry.get("ts")
            if isinstance(ts, str) and not TS_RE.match(ts):
                problems.append(f"line {number}: ts is not a UTC ISO-8601 timestamp: {ts!r}")
        else:
            problems.append(f"line {number}: a line must be a JSON object")
    return lines, problems
