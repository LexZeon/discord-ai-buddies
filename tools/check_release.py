"""Check staged blobs and reachable history. Print file names and categories only."""
from __future__ import annotations

import argparse
from pathlib import Path, PurePosixPath
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = {
    "LICENSE", ".gitignore", ".gitattributes", "Start AI Buddies.cmd", "README.md",
    "README.zh-CN.md", "AGENTS.md", "requirements.in", "requirements.txt", "deploy.py",
    "SECURITY.md", "CONTRIBUTING.md",
}
ART = {"avatar.png", "otter.png", "owl.png", "lynx.png", "sun.png", "cat.png"}
RULES = {
    "private key": rb"-----BEGIN (?:[A-Z ]+)?PRIVATE KEY-----",
    "API key": rb"(?<![a-z0-9])sk-[A-Za-z0-9_-]{15,}",
    "GitHub credential": rb"(?:gh[pousr]_[A-Za-z0-9]{24,}|github_pat_[a-z0-9_]{20,})",
    "Discord token": rb"(?:mfa\.[\w-]{25,}|[\w-]{22,32}\.[\w-]{5,8}\.[\w-]{23,})",
    "inline credential": rb"(?i)(?:authorization\s*[:=]\s*['" + b'"' + rb"]?(?:bot|bearer)\s+[\w.-]{12,}|https?://[^\s/]+:[^\s/]+@)",
    "Discord invite or webhook": rb"(?i)https?://(?:discord\.gg/[a-z0-9_-]+|(?:\w+\.)?discord(?:app)?\.com/(?:invite/|api/(?:v\d+/)?webhooks/|channels/\d))",
    "home directory": rb"(?i)(?:[a-z]:[\\/]+users[\\/]+[^\\/\s]+|/(?:users|home)/[^/\s]+/)",
    "possible Discord identifier": rb"(?<![a-z0-9])\d{15,21}(?![a-z0-9])",
    "email address": rb"(?i)[a-z0-9_.+-]+@[a-z0-9._-]+\.[a-z]{2,}",
}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL)


def accepted(path):
    p = PurePosixPath(path)
    if path in ROOT_FILES:
        return True
    if len(p.parts) != 2:
        return False
    folder, name = p.parts
    if folder == "assets":
        return name in ART
    if folder in {"app", "tests", "tools"}:
        return re.fullmatch(r"[a-z_][a-z0-9_]*\.py", name) is not None
    return folder == "docs" and re.fullmatch(r"[\w.-]+\.md", name) is not None


def scan_text(data, *, fixture=False):
    issues = []
    for label, pattern in RULES.items():
        for match in re.finditer(pattern, data, re.I):
            if label == "email address" and fixture:
                domain = match[0].lower().split(b"@")[-1]
                if domain.endswith(b".example") or domain in (b"example.net", b"example.org", b"example.com"):
                    continue
            issues.append(label)
            break
    if b"\0" in data:
        issues.append("unexpected binary")
    return issues


def png_issues(data):
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ["bad PNG signature"]
    position = 8
    while position + 12 <= len(data):
        size = int.from_bytes(data[position:position+4], "big")
        kind = data[position+4:position+8]
        payload = data[position+8:position+8+size]
        position += size + 12
        if kind not in {b"IHDR", b"IDAT", b"IEND", b"caBX", b"PLTE", b"tRNS", b"sRGB", b"gAMA", b"pHYs"}:
            return ["review PNG metadata"]
        if kind == b"caBX":
            if b"c2pa" not in payload or re.search(rb"(?i)(prompt|user_id|username|discord\.gg|file://|GPSLatitude)", payload):
                return ["review image provenance"]
        if kind == b"IEND":
            return [] if position == len(data) else ["trailing PNG data"]
    return ["incomplete PNG"]


def staged():
    for row in git("ls-files", "--stage", "-z").split(b"\0"):
        if row:
            info, path = row.split(b"\t", 1)
            mode, oid, stage = info.split()
            yield path.decode(), mode if stage == b"0" else b"conflict", oid.decode()


def history():
    for rev in git("rev-list", "--all").splitlines():
        for row in git("ls-tree", "-r", "-z", rev.decode()).split(b"\0"):
            if row:
                info, path = row.split(b"\t", 1)
                mode, _, oid = info.split()
                yield path.decode(), mode, oid.decode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", action="store_true", help="Also check reachable committed snapshots.")
    parser.add_argument("--noreply", action="store_true", help="Require GitHub no-reply commit emails.")
    opts = parser.parse_args()
    seen = set()
    failures = 0
    for source in (staged(), history() if opts.history else ()):
        for path, mode, oid in source:
            if (path, oid) in seen:
                continue
            seen.add((path, oid))
            if not accepted(path) or mode not in (b"100644", b"100755"):
                print("BLOCK · unexpected path, mode or unresolved file")
                failures += 1
                continue
            blob = git("cat-file", "blob", oid)
            issues = (png_issues(blob) if path.endswith(".png") else
                      scan_text(blob, fixture=path.startswith("tests/")))
            if issues:
                failures += 1
                print(f"BLOCK · {path} · {', '.join(issues)}")
    if opts.noreply:
        emails = []
        for var in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):
            emails.extend(re.findall(rb"<([^>]+)>", git("var", var)))
        if opts.history:
            emails.extend(git("log", "--all", "--format=%ae%n%ce").splitlines())
        if len(emails) < 2 or any(not email.lower().endswith(b"@users.noreply.github.com") for email in emails):
            failures += 1
            print("BLOCK · review author and committer emails")
    if not seen:
        print("No staged files found.")
        return 1
    print(f"Reviewed {len(seen)} distinct file versions. Flags = {failures}.")
    return int(bool(failures))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, UnicodeError, subprocess.CalledProcessError):
        print("Unable to verify the Git index or history.")
        raise SystemExit(2)
