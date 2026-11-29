#!/usr/bin/env python3
"""Repository hygiene checks that need no hardware and no third-party packages.

Run it before opening a pull request:

    python scripts/check_repo.py

It checks three things:

1. every Python file compiles (same as CI's compileall step);
2. no leaked secrets or personal paths/identifiers in tracked text files;
3. every relative Markdown link points at a file that exists.

Exit code 0 = clean, 1 = at least one finding (details on stdout).
"""
from __future__ import annotations

import compileall
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TEXT_EXT = {
    ".py", ".md", ".txt", ".json", ".yml", ".yaml", ".cff", ".bat", ".cmd",
    ".cfg", ".ini", ".toml", ".spec", ".c", ".h", ".ino",
}

# Files that legitimately contain example strings resembling the patterns below.
SKIP_FILES = {
    os.path.join("scripts", "check_repo.py"),   # this file defines the patterns
}

SECRET_PATTERNS = [
    (re.compile(r"sk-[A-Za-z0-9]{16,}"), "OpenAI-style API key"),
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"), "GitHub token"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "AWS access key id"),
    (re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"), "Slack token"),
    (re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_-]{30,}\b"), "Telegram bot token"),
]

PII_PATTERNS = [
    (re.compile(r"[A-Za-z]:\\Users\\[^\\\s\"']+"), "absolute Windows user path"),
    (re.compile(r"/Users/[^/\s\"']+"), "absolute macOS user path"),
    (re.compile(r"(?<![\d.])1[3-9]\d{9}(?![\d.])"), "CN mobile number"),
    (re.compile(r"[\w.+-]+@(?:qq|163|126|gmail|outlook|foxmail|hotmail)\.com"), "personal e-mail"),
]

LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


def iter_text_files():
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in {".git", "__pycache__", ".mypy_cache"}]
        for name in filenames:
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, ROOT)
            if rel in SKIP_FILES:
                continue
            if os.path.splitext(name)[1].lower() not in TEXT_EXT:
                continue
            yield path, rel


def read(path):
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            with open(path, encoding=enc) as fh:
                return fh.read()
        except UnicodeDecodeError:
            continue
    return ""


def check_python_compiles():
    ok = compileall.compile_dir(os.path.join(ROOT, "firmware"), quiet=1, force=True)
    ok &= compileall.compile_dir(os.path.join(ROOT, "host"), quiet=1, force=True)
    ok &= compileall.compile_dir(os.path.join(ROOT, "scripts"), quiet=1, force=True)
    return [] if ok else ["python -m compileall reported a syntax error (see above)"]


def check_secrets_and_pii():
    findings = []
    for path, rel in iter_text_files():
        text = read(path)
        for lineno, line in enumerate(text.splitlines(), 1):
            for pattern, label in SECRET_PATTERNS + PII_PATTERNS:
                for match in pattern.finditer(line):
                    findings.append(f"{rel}:{lineno}: {label}: {match.group(0)[:40]}")
    return findings


def check_markdown_links():
    findings = []
    for path, rel in iter_text_files():
        if not rel.lower().endswith(".md"):
            continue
        base = os.path.dirname(path)
        for lineno, line in enumerate(read(path).splitlines(), 1):
            for target in LINK_RE.findall(line):
                target = target.strip()
                if not target or target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                target = target.split("#", 1)[0].strip()
                if not target:
                    continue
                candidate = os.path.normpath(os.path.join(base, target))
                if not os.path.exists(candidate):
                    findings.append(f"{rel}:{lineno}: broken link -> {target}")
    return findings


def main() -> int:
    checks = [
        ("python compiles", check_python_compiles),
        ("secrets / PII", check_secrets_and_pii),
        ("markdown links", check_markdown_links),
    ]
    failed = 0
    for name, fn in checks:
        findings = fn()
        if findings:
            failed += 1
            print(f"FAIL  {name}")
            for item in findings:
                print(f"      {item}")
        else:
            print(f"ok    {name}")
    print()
    print("clean" if failed == 0 else f"{failed} check(s) failed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
