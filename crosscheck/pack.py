"""Loading an artifact pack: claims, text, CSV tables and hashes (SPEC_V01 §2–§3).

A pack is a directory holding ``report.md``, ``claims.json``, ``manifest.json``
and ``data/*.csv``. Every path inside a claim is relative to the pack root and
must stay inside it.
"""

import csv
import hashlib
import json
from pathlib import Path, PurePosixPath

CLAIMS_SCHEMA = "crosscheck.claims/0.1"
MANIFEST_SCHEMA = "crosscheck.manifest/0.1"


class PackError(Exception):
    """The pack directory or its ``claims.json`` cannot be used."""


def is_safe_relpath(rel):
    """True when ``rel`` is a relative path with no ``..`` component.

    Absolute paths (``/x``, ``C:\\x``) and parent traversal are rejected, because
    a claim must only be able to read files inside its own pack.
    """
    if not isinstance(rel, str) or not rel:
        return False
    if rel.startswith(("/", "\\")) or (len(rel) > 1 and rel[1] == ":"):
        return False
    parts = PurePosixPath(rel.replace("\\", "/")).parts
    return bool(parts) and ".." not in parts


class Pack:
    """Read-only view of one pack directory."""

    def __init__(self, root):
        self.root = Path(root)
        if not self.root.is_dir():
            raise PackError(f"pack directory not found: {root}")

    def path(self, rel):
        """Return the absolute path of ``rel``; raises for unsafe paths."""
        if not is_safe_relpath(rel):
            raise PackError(f"unsafe path: {rel!r}")
        return self.root / rel

    def exists(self, rel):
        """True when ``rel`` names a regular file inside the pack."""
        try:
            return self.path(rel).is_file()
        except PackError:
            return False

    def read_text(self, rel):
        """Return the UTF-8 text of ``rel``."""
        return self.path(rel).read_text(encoding="utf-8")

    def read_csv(self, rel):
        """Return ``(header, rows)``; rows are dicts keyed by column name."""
        with open(self.path(rel), encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            header = list(reader.fieldnames or [])
            rows = [dict(row) for row in reader]
        return header, rows

    def sha256(self, rel):
        """Hex sha256 of the bytes of ``rel``."""
        return hashlib.sha256(self.path(rel).read_bytes()).hexdigest()


def load_claims(pack):
    """Return the claim list of ``claims.json``; raises :class:`PackError`."""
    try:
        data = json.loads(pack.read_text("claims.json"))
    except FileNotFoundError as exc:
        raise PackError("claims.json not found in pack") from exc
    except json.JSONDecodeError as exc:
        raise PackError(f"claims.json is not valid JSON: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema") != CLAIMS_SCHEMA:
        raise PackError(f"claims.json schema must be {CLAIMS_SCHEMA!r}")
    claims = data.get("claims")
    if not isinstance(claims, list):
        raise PackError("claims.json must contain a 'claims' list")
    return claims


def pack_sha256(pack):
    """sha256 over a canonical listing of every file in the pack.

    The listing is ``"<relpath> <sha256>\\n"`` per file, sorted by path, so the
    same bytes always give the same pack hash regardless of file order or mtime.
    """
    entries = []
    for path in sorted(p for p in pack.root.rglob("*") if p.is_file()):
        rel = path.relative_to(pack.root).as_posix()
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        entries.append(f"{rel} {digest}\n")
    return hashlib.sha256("".join(entries).encode("utf-8")).hexdigest()
