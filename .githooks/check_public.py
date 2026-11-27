"""Check the Git index or every commit being pushed; never print secret values."""

import json
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
MODE = "documents"
TEXT_SUFFIXES = {".py", ".ts", ".js", ".cjs", ".mjs", ".vue", ".json", ".md", ".txt", ".ps1", ".ini", ".toml", ".yaml", ".yml", ".html", ".example"}


def git(*args):
    result = subprocess.run(
        ["git", "-c", "safe.directory=" + ROOT.as_posix(), "-C", str(ROOT), *args],
        capture_output=True,
        check=True,
    )
    return result.stdout


def forbidden(path):
    value = PurePosixPath(path)
    if MODE == "documents":
        allowed = path in {".gitignore", ".gitattributes"} or path.startswith(("image/", ".githooks/")) or (len(value.parts) == 1 and value.suffix == ".md")
        return not allowed or any(word in path for word in ("简历", "个人信息"))
    if any(part in {"private", "local", "data", ".venv", "node_modules", "dist", "artifacts", "screenshots", "__pycache__", ".pytest_cache", ".ruff_cache", "_verification", "_shots", "backups"} for part in value.parts):
        return True
    if value.name.startswith(".env") and value.name != ".env.example":
        return True
    if value.name == ".privacy-markers.json" or value.name.endswith(".local.json"):
        return True
    if value.suffix.lower() in {".db", ".sqlite", ".sqlite3", ".pdf", ".docx", ".zip", ".log", ".pyc"} or ".db-" in value.name:
        return True
    if len(value.parts) == 1 and value.suffix.lower() == ".html" and value.name != "page.template.html":
        return True
    return any(part in {"简历", "面试题", "项目学习", "output", "tmp"} for part in value.parts)


def check(tree=None):
    paths = git("ls-tree", "-rz", "--name-only", tree) if tree else git("ls-files", "-z")
    marker_path = ROOT / ".privacy-markers.json"
    markers = json.loads(marker_path.read_text(encoding="utf-8")).get("markers", []) if marker_path.exists() else []
    failures = []
    checked = 0
    for raw in paths.split(b"\0"):
        if not raw:
            continue
        path = raw.decode("utf-8")
        checked += 1
        if forbidden(path):
            failures.append((path, "private/generated path"))
            continue
        if any(marker in path for marker in markers):
            failures.append((path, "personal identifier in path"))
            continue
        if PurePosixPath(path).suffix not in TEXT_SUFFIXES and not path.startswith(".githooks/"):
            continue
        blob = git("show", f"{tree}:{path}" if tree else f":{path}")
        value = blob.decode("utf-8-sig", errors="replace")
        if any(marker and marker in value for marker in markers):
            failures.append((path, "personal identifier or local credential"))
        if re.search(r"\b(?:sk-[A-Za-z0-9_-]{24,}|gh[pousr]_[A-Za-z0-9]{30,})\b", value):
            failures.append((path, "credential-shaped value"))
    if failures:
        for path, reason in failures[:25]:
            print(f"BLOCKED: {path} ({reason})", file=sys.stderr)
        print("Privacy check rejected this operation. Clean the index/history; .gitignore does not remove old commits.", file=sys.stderr)
        return False
    print(f"Privacy check passed: {checked} files" + (f", commit {tree[:12]}" if tree else ", Git index"))
    return True


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in {"staged", "push", "head"}:
        raise SystemExit("Usage: check_public.py staged|push|head")
    if sys.argv[1] == "staged":
        return 0 if check() else 1
    if sys.argv[1] == "head":
        return 0 if check("HEAD") else 1
    for line in sys.stdin:
        fields = line.split()
        if len(fields) != 4:
            return 1
        _, local_sha, _, remote_sha = fields
        if set(local_sha) == {"0"}:
            continue
        # Check full history on a new branch; otherwise check the outgoing range.
        args = ["rev-list", local_sha]
        if set(remote_sha) != {"0"}:
            if subprocess.run(["git", "-C", str(ROOT), "cat-file", "-e", remote_sha], capture_output=True).returncode == 0:
                args.extend(["--not", remote_sha])
        for commit in git(*args).decode().splitlines():
            if not check(commit):
                return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
