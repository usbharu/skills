#!/usr/bin/env python3
"""Find .usbharu notes relevant to the current branch and task.

Python 3.8+ / standard library only. Prints a human summary by default and
JSON with --json. The notes root is ``<git-common-dir>/.usbharu`` so every
linked worktree reads the same notes.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

STOPWORDS = {
    # English branch and task noise
    "feat", "feature", "fix", "bugfix", "chore", "docs", "doc", "test",
    "tests", "wip", "update", "add", "remove", "refactor", "main", "master",
    "develop", "development", "release", "hotfix", "the", "and", "for",
    "with", "from", "this", "that", "into", "about", "issue", "notes",
    "note", "usbharu", "md", "work", "task", "code",
    # Japanese generic words
    "について", "の", "を", "に", "は", "が", "で", "と", "から", "まで",
    "より", "する", "した", "して", "です", "ます", "こと", "もの", "ため",
    "今回", "前回", "過去", "内容", "結果", "方法", "理由", "確認", "調査",
    "実装", "メモ", "ノート", "対応", "修正", "追加", "変更", "共有",
}


def run_git(args, cwd=None):
    """Run git and return stdout, or None when git fails."""
    try:
        proc = subprocess.run(
            ["git"] + args,
            cwd=str(cwd) if cwd else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
        )
    except (OSError, ValueError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def repo_root():
    out = run_git(["rev-parse", "--show-toplevel"])
    if not out:
        return None
    return Path(out).resolve()


def common_dir(root):
    """Resolve the common git dir. Absolute form first, relative fallback."""
    out = run_git(
        ["rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=root,
    )
    if out:
        return Path(out).resolve()
    out = run_git(["rev-parse", "--git-common-dir"], cwd=root)
    if not out:
        return None
    path = Path(out)
    if not path.is_absolute():
        path = root / path
    return path.resolve()


def current_branch(root):
    out = run_git(["symbolic-ref", "--quiet", "--short", "HEAD"], cwd=root)
    if out:
        return out
    out = run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=root)
    return out or "HEAD"


def head_commit(root):
    return run_git(["rev-parse", "--short=8", "HEAD"], cwd=root) or ""


def unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        try:
            return json.loads(value)
        except ValueError:
            return value[1:-1]
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")
    return value


def split_front_matter(text):
    """Return (metadata dict, body text). Tolerates a missing front matter."""
    text = text.lstrip("\ufeff")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            end = index
            break
    if end is None:
        return {}, text

    meta = {}
    current_key = None
    for raw in lines[1:end]:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if raw.startswith(("  - ", "- ")) and current_key:
            item = raw.strip()[2:].strip()
            existing = meta.get(current_key)
            if not isinstance(existing, list):
                existing = [] if existing in (None, "") else [existing]
            existing.append(unquote(item))
            meta[current_key] = existing
            continue
        if ":" not in raw:
            continue
        key, value = raw.split(":", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        current_key = key
        if value == "":
            meta[key] = []
        elif value.startswith("[") and value.endswith("]"):
            inner = value[1:-1].strip()
            meta[key] = [unquote(part.strip()) for part in inner.split(",") if part.strip()]
        else:
            meta[key] = unquote(value)

    body = "\n".join(lines[end + 1:])
    if text.endswith("\n"):
        body += "\n"
    return meta, body


def as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    return [str(value).strip()]


def first_heading(body):
    for line in body.splitlines():
        match = re.match(r"^#\s+(.+?)\s*$", line)
        if match:
            return match.group(1).strip()
    return ""


def parse_date(value):
    match = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", value or "")
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def read_note(path, notes_root):
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    meta, body = split_front_matter(text)
    title_values = as_list(meta.get("title"))
    title = title_values[0] if title_values else first_heading(body) or path.stem
    branches = as_list(meta.get("branch") or meta.get("branches"))
    commits = as_list(meta.get("commit") or meta.get("commits"))
    note_date = as_list(meta.get("date"))
    excerpt = " ".join(body.strip().split())
    if len(excerpt) > 400:
        excerpt = excerpt[:400] + "..."
    return {
        "path": str(path),
        "relative_path": str(path.relative_to(notes_root)),
        "title": title,
        "date": note_date[0] if note_date else "",
        "branches": branches,
        "commits": commits,
        "body_chars": len(body),
        "search_text": body.lower(),
        "excerpt": excerpt,
    }


def extract_keywords(task, branch, explicit):
    words = []

    def add(word):
        word = word.strip()
        if len(word) < 2:
            return
        if word.lower() in STOPWORDS:
            return
        if word.lower() not in [existing.lower() for existing in words]:
            words.append(word)

    for word in explicit:
        add(word)

    if task:
        # ASCII identifiers are the most useful keywords in code notes.
        for word in re.findall(r"[A-Za-z][A-Za-z0-9_.-]{1,}", task):
            add(word)
        # Keep Japanese phrases only when the user wrote short separated terms.
        for word in re.split(r"[\s、。,.!?()\[\]{}「」『』:;\"'`]+", task):
            if not word:
                continue
            has_cjk = any(
                "\u3040" <= char <= "\u30ff" or "\u4e00" <= char <= "\u9fff"
                for char in word
            )
            if has_cjk and len(word) <= 12:
                add(word)

    if branch:
        for word in re.split(r"[/_.-]+", branch):
            add(word)

    return words


def score_note(note, branch, head, keywords, today):
    score = 0
    reasons = []
    branch_lower = [item.lower() for item in note["branches"]]

    if branch and branch.lower() in branch_lower:
        score += 100
        reasons.append("branch match: " + branch)
    else:
        base_branches = [
            item for item in branch_lower
            if item in ("main", "master", "develop", "development")
        ]
        if base_branches:
            score += 10
            reasons.append("base branch: " + ", ".join(base_branches))

    name = Path(note["path"]).stem.lower()
    title = note["title"].lower()
    body = note["search_text"]
    for keyword in keywords:
        lowered = keyword.lower()
        if lowered in name:
            score += 25
            reasons.append("filename: " + keyword)
        elif lowered in title:
            score += 15
            reasons.append("title: " + keyword)
        elif lowered in body:
            score += 5
            reasons.append("body: " + keyword)

    if branch:
        slug = re.sub(r"[^a-z0-9]+", "-", branch.lower()).strip("-")
        if len(slug) > 3 and slug in name:
            score += 40
            reasons.append("branch slug in filename")

    for commit in note["commits"]:
        commit_lower = commit.lower()
        if head and (
            commit_lower.startswith(head.lower())
            or head.lower().startswith(commit_lower)
        ):
            score += 20
            reasons.append("HEAD commit match")
            break

    note_date = parse_date(note["date"])
    if note_date:
        age_days = (today - note_date).days
        if age_days >= 0:
            score += max(0, 10 - age_days // 10)

    return score, reasons


def is_relevant(reasons):
    prefixes = (
        "branch match",
        "filename:",
        "title:",
        "body:",
        "branch slug",
        "HEAD commit match",
    )
    return any(reason.startswith(prefixes) for reason in reasons)


def build_result(args):
    root = repo_root()
    if root is None:
        return None
    common = common_dir(root)
    if common is None:
        return None
    notes_root = common / ".usbharu"
    branch = current_branch(root)
    head = head_commit(root)
    keywords = extract_keywords(args.task, branch, args.keyword)
    today = date.today()

    notes = []
    if notes_root.is_dir():
        for path in sorted(notes_root.rglob("*.md")):
            if not path.is_file():
                continue
            note = read_note(path, notes_root)
            if note:
                notes.append(note)

    candidates = []
    for note in notes:
        score, reasons = score_note(note, branch, head, keywords, today)
        if not args.all and not is_relevant(reasons):
            continue
        candidate = {key: value for key, value in note.items() if key != "search_text"}
        candidate["score"] = score
        candidate["reasons"] = reasons
        candidates.append(candidate)

    candidates.sort(key=lambda item: item["date"], reverse=True)
    candidates.sort(key=lambda item: item["score"], reverse=True)

    limit = args.limit
    if args.all:
        limit = len(candidates)
    if limit >= 0:
        candidates = candidates[:limit]

    return {
        "ok": True,
        "repo_root": str(root),
        "git_common_dir": str(common),
        "notes_root": str(notes_root),
        "notes_root_exists": notes_root.is_dir(),
        "current_branch": branch,
        "head_commit": head,
        "keywords": keywords,
        "total_notes": len(notes),
        "candidates": candidates,
    }


def print_human(result):
    print("Repository: " + result["repo_root"])
    print("Notes root: " + result["notes_root"])
    if not result["notes_root_exists"]:
        print("  (not found)")
    print("Current branch: " + result["current_branch"])
    print("HEAD: " + result["head_commit"])
    print("Keywords: " + (", ".join(result["keywords"]) or "(none)"))
    print("")
    if not result["candidates"]:
        print("No relevant notes found.")
        return
    print(
        "Candidates (%d shown / %d notes):"
        % (len(result["candidates"]), result["total_notes"])
    )
    for index, candidate in enumerate(result["candidates"], 1):
        print("")
        print(
            "%d. [score %d] %s / %s"
            % (index, candidate["score"], candidate["date"] or "no date", candidate["title"])
        )
        print("   path: " + candidate["path"])
        if candidate["branches"]:
            print("   branch: " + ", ".join(candidate["branches"]))
        if candidate["commits"]:
            print("   commit: " + ", ".join(candidate["commits"]))
        if candidate["reasons"]:
            print("   why: " + "; ".join(candidate["reasons"]))
        if candidate["excerpt"]:
            print("   excerpt: " + candidate["excerpt"])


def main():
    parser = argparse.ArgumentParser(
        description="Find .usbharu notes relevant to the current branch and task."
    )
    parser.add_argument("--task", default="", help="Task summary used for keyword extraction")
    parser.add_argument(
        "--keyword",
        action="append",
        default=[],
        help="Explicit keyword (repeatable). Use this for Japanese terms.",
    )
    parser.add_argument("--limit", type=int, default=5, help="Maximum candidates (default: 5)")
    parser.add_argument("--all", action="store_true", help="List all notes, ignoring relevance")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of a summary")
    args = parser.parse_args()

    result = build_result(args)
    if result is None:
        print("error: not a git repository", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_human(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
