#!/usr/bin/env python3
"""
public_guard.py - Fail when a tracked file matches a private denylist.

The denylist never lives in the repository. Pass its path as the first
argument or in the CAPIVA_DENYLIST environment variable. The file holds one
regular expression per line, matched case-insensitively. Blank lines and
lines starting with # are ignored.

The guard scans every file git tracks: the path itself and each line of
text content (binary files are skipped). Findings print as file:line only,
never the matched text, so a CI log cannot leak what the list protects.
A match in the path prints as file:0.

Usage:
  python3 scripts/public_guard.py <denylist>
  CAPIVA_DENYLIST=<denylist> python3 scripts/public_guard.py
  python3 scripts/public_guard.py --self-test

Exit 0 when clean, 1 on findings, 2 on a usage or denylist error.
"""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_patterns(path: Path):
    patterns = []
    for n, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            patterns.append(re.compile(line, re.IGNORECASE))
        except re.error as e:
            raise ValueError(f"denylist line {n}: invalid regex ({e})") from e
    return patterns


def tracked_files(root: Path):
    out = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True,
                         check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def scan(root: Path, patterns):
    findings = []
    for rel in tracked_files(root):
        if any(p.search(rel) for p in patterns):
            findings.append(f"{rel}:0")
        try:
            data = (root / rel).read_bytes()
        except OSError:
            continue
        if b"\0" in data[:8192]:
            continue
        text = data.decode("utf-8", errors="replace")
        for n, line in enumerate(text.splitlines(), 1):
            if any(p.search(line) for p in patterns):
                findings.append(f"{rel}:{n}")
    return findings


def self_test():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        (root / "clean.md").write_text("nothing here\n", encoding="utf-8")
        (root / "notes.md").write_text("line one\nmentions Secret-Token\n", encoding="utf-8")
        (root / "acme-plan.txt").write_text("plain\n", encoding="utf-8")
        (root / "blob.bin").write_bytes(b"\0secret-token\0")
        (root / "untracked.md").write_text("secret-token\n", encoding="utf-8")
        subprocess.run(["git", "add", "clean.md", "notes.md", "acme-plan.txt", "blob.bin"],
                       cwd=root, check=True)
        deny = root.parent / f"{root.name}-deny.txt"
        deny.write_text("# comment\n\nsecret-token\nACME\n", encoding="utf-8")
        try:
            got = sorted(scan(root, load_patterns(deny)))
        finally:
            deny.unlink()
        want = ["acme-plan.txt:0", "notes.md:2"]
        print(f"self-test: findings {got}")
        return got == want


def main():
    if "--self-test" in sys.argv:
        ok = self_test()
        print("self-test:", "PASS" if ok else "FAIL")
        sys.exit(0 if ok else 1)
    source = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("CAPIVA_DENYLIST", "")
    if not source:
        print("usage: public_guard.py <denylist> (or set CAPIVA_DENYLIST)")
        sys.exit(2)
    try:
        patterns = load_patterns(Path(source))
    except (OSError, ValueError) as e:
        print(f"public_guard: cannot use denylist ({e})")
        sys.exit(2)
    findings = scan(ROOT, patterns)
    if findings:
        print(f"public_guard: {len(findings)} finding(s)")
        for f in findings:
            print(f"  {f}")
        sys.exit(1)
    print(f"public_guard: clean ({len(patterns)} patterns)")
    sys.exit(0)


if __name__ == "__main__":
    main()
