#!/usr/bin/env python3
"""Pre-commit scan: block absolute local paths, e-mail addresses and credential-looking strings.

Usage: python3 tools/scan_secrets.py [root]
Exit 0 = clean, 1 = findings, 2 = usage error.
"""

import os
import re
import subprocess
import sys

SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules"}

RULES = [
    ("abs-path", re.compile("/" + "Users/" + "|" + "/" + "home/" + "|" + "/" + "var/folders/" + "|" + "C:" + r"\\Users")),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("openai-key", re.compile("sk" + "-" + r"[A-Za-z0-9]{20,}")),
    ("github-token", re.compile("gh" + "[pousr]_" + r"[A-Za-z0-9]{20,}" + "|" + "github" + "_pat_" + r"[A-Za-z0-9_]{20,}")),
    ("slack-token", re.compile("xo" + "x[abpr]-" + r"[A-Za-z0-9-]{10,}")),
    ("aws-key-id", re.compile("AK" + "IA" + r"[0-9A-Z]{16}")),
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    (
        "assigned-secret",
        re.compile(r"(?i)(api[_-]?key|secret|token|password)\s*[:=]\s*['\"][^'\"]{8,}['\"]"),
    ),
]


def iter_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            yield os.path.join(dirpath, name)


def candidate_files(root):
    """Files git would commit, so local-only files stay out of the scan."""
    try:
        result = subprocess.run(
            ["git", "-C", root, "ls-files", "--cached", "--others", "--exclude-standard"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return list(iter_files(root))
    return [os.path.join(root, path) for path in result.stdout.splitlines() if path]


def main(argv):
    root = argv[1] if len(argv) > 1 else "."
    if not os.path.isdir(root):
        print(f"not a directory: {root}", file=sys.stderr)
        return 2

    paths = candidate_files(root)
    findings = []
    for path in paths:
        try:
            with open(path, encoding="utf-8") as handle:
                lines = handle.read().splitlines()
        except (UnicodeDecodeError, OSError):
            continue
        for lineno, line in enumerate(lines, start=1):
            for rule, pattern in RULES:
                for match in pattern.finditer(line):
                    findings.append((path, lineno, rule, match.group(0)))

    for path, lineno, rule, text in findings:
        print(f"{path}:{lineno}: {rule}: {text}")

    if findings:
        print(f"FAIL: {len(findings)} finding(s)")
        return 1
    print(f"OK: scanned {len(paths)} file(s), no findings")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
