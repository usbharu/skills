#!/usr/bin/env python3
"""Create and update .usbharu notes.

Python 3.8+ / standard library only. The notes root is
``<git-common-dir>/.usbharu`` so every linked worktree shares the same notes.
"""

import argparse
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

KNOWN_KEYS = ("title", "date", "updated", "branch", "commit")


def run_git(args, cwd=None):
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


def resolve_paths():
    root_out = run_git(["rev-parse", "--show-toplevel"])
    if not root_out:
        return None
    root = Path(root_out).resolve()
    common_out = run_git(
        ["rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=root
    )
    if common_out:
        common = Path(common_out).resolve()
    else:
        common_out = run_git(["rev-parse", "--git-common-dir"], cwd=root)
        if not common_out:
            return None
        common = Path(common_out)
        if not common.is_absolute():
            common = root / common
        common = common.resolve()
    branch = run_git(["symbolic-ref", "--quiet", "--short", "HEAD"], cwd=root)
    if not branch:
        branch = run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=root) or "HEAD"
    head = run_git(["rev-parse", "--short=8", "HEAD"], cwd=root) or ""
    return {
        "root": root,
        "common": common,
        "notes_root": common / ".usbharu",
        "branch": branch,
        "head": head,
    }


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


def yaml_scalar(value):
    value = str(value)
    if value == "":
        return '""'
    if re.match(r"^[A-Za-z0-9_./-]+$", value) and not value.startswith(("-", "?")):
        return value
    return json.dumps(value, ensure_ascii=False)


def render_front_matter(meta):
    ordered = {}
    for key in KNOWN_KEYS:
        if key in meta:
            ordered[key] = meta[key]
    for key, value in meta.items():
        if key not in ordered:
            ordered[key] = value

    lines = ["---"]
    for key, value in ordered.items():
        values = as_list(value) if isinstance(value, list) else []
        if isinstance(value, list):
            if not values:
                continue
            if len(values) == 1:
                lines.append("%s: %s" % (key, yaml_scalar(values[0])))
            else:
                lines.append("%s:" % key)
                for item in values:
                    lines.append("  - %s" % yaml_scalar(item))
        else:
            lines.append("%s: %s" % (key, yaml_scalar(value)))
    lines.append("---")
    return "\n".join(lines) + "\n"


def slugify(value):
    value = value.strip().lower()
    value = re.sub(r"[\s_]+", "-", value)
    value = re.sub(r"[^a-z0-9\u3040-\u30ff\u4e00-\u9fff-]+", "-", value)
    value = re.sub(r"-{2,}", "-", value).strip("-")
    value = value[:60].strip("-")
    return value or "note"


def safe_folder(folder):
    if not folder:
        return None
    parts = []
    for part in Path(folder).parts:
        if part in ("", ".", ".."):
            continue
        if part.startswith("."):
            raise ValueError("folder part must not start with '.'")
        parts.append(part)
    if not parts:
        return None
    return Path(*parts)


def unique_path(path):
    if not path.exists():
        return path
    counter = 2
    while True:
        candidate = path.with_name("%s-%d%s" % (path.stem, counter, path.suffix))
        if not candidate.exists():
            return candidate
        counter += 1


def add_unique(values, new_value):
    new_value = str(new_value).strip()
    if not new_value:
        return values
    for existing in values:
        if existing.lower() == new_value.lower():
            return values
    values.append(new_value)
    return values


def read_note(path):
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    meta, body = split_front_matter(text)
    return {"meta": meta, "body": body, "text": text}


def resolve_note_path(raw_path, paths):
    candidates = []
    raw = Path(raw_path)
    if raw.is_absolute():
        candidates.append(raw)
    else:
        candidates.append(Path.cwd() / raw)
        candidates.append(paths["notes_root"] / raw)
        candidates.append(paths["root"] / raw)
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return None


def cmd_path(args):
    paths = resolve_paths()
    if paths is None:
        print("error: not a git repository", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({
            "repo_root": str(paths["root"]),
            "git_common_dir": str(paths["common"]),
            "notes_root": str(paths["notes_root"]),
            "notes_root_exists": paths["notes_root"].is_dir(),
            "current_branch": paths["branch"],
            "head_commit": paths["head"],
        }, ensure_ascii=False, indent=2))
    else:
        print(paths["notes_root"])
    return 0


def cmd_new(args):
    paths = resolve_paths()
    if paths is None:
        print("error: not a git repository", file=sys.stderr)
        return 2

    title = (args.title or "").strip()
    if not title:
        print("error: --title is required", file=sys.stderr)
        return 2

    note_date = args.date or date.today().isoformat()
    branches = []
    for branch in (args.branch or [paths["branch"]]):
        add_unique(branches, branch)
    commits = []
    for commit in (args.commit or ([paths["head"]] if paths["head"] else [])):
        add_unique(commits, commit)

    try:
        folder = safe_folder(args.folder)
    except ValueError as error:
        print("error: %s" % error, file=sys.stderr)
        return 2

    notes_root = paths["notes_root"]
    target_dir = notes_root / folder if folder else notes_root
    target_dir.mkdir(parents=True, exist_ok=True)

    slug = args.slug or slugify(title)
    target = unique_path(target_dir / ("%s-%s.md" % (note_date, slug)))

    if args.body_file:
        body = Path(args.body_file).read_text(encoding="utf-8")
        if not body.lstrip().startswith("#"):
            body = "# %s\n\n%s" % (title, body.lstrip())
    else:
        body = "# %s\n\n## メモ\n- \n" % title
    body = body.lstrip("\n")
    if not body.endswith("\n"):
        body += "\n"

    meta = {
        "title": title,
        "date": note_date,
        "branch": branches,
        "commit": commits,
    }
    target.write_text(render_front_matter(meta) + "\n" + body, encoding="utf-8")

    result = {
        "ok": True,
        "path": str(target),
        "relative_path": str(target.relative_to(notes_root)),
        "title": title,
        "date": note_date,
        "branch": branches,
        "commit": commits,
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("created: " + str(target))
        print("branch: " + ", ".join(branches))
        if commits:
            print("commit: " + ", ".join(commits))
    return 0


def cmd_context(args):
    paths = resolve_paths()
    if paths is None:
        print("error: not a git repository", file=sys.stderr)
        return 2

    target = resolve_note_path(args.path, paths)
    if target is None:
        print("error: note not found: " + args.path, file=sys.stderr)
        return 2

    loaded = read_note(target)
    if loaded is None:
        print("error: cannot read note: " + str(target), file=sys.stderr)
        return 2
    meta = loaded["meta"]
    if not meta:
        print("error: note has no YAML front matter: " + str(target), file=sys.stderr)
        return 2

    branches = as_list(meta.get("branch") or meta.get("branches"))
    commits = as_list(meta.get("commit") or meta.get("commits"))
    added_branches = []
    added_commits = []

    for branch in (args.branch or [paths["branch"]]):
        before = len(branches)
        add_unique(branches, branch)
        if len(branches) > before:
            added_branches.append(branch)
    for commit in (args.commit or ([paths["head"]] if paths["head"] else [])):
        before = len(commits)
        add_unique(commits, commit)
        if len(commits) > before:
            added_commits.append(commit)

    meta["branch"] = branches
    meta["commit"] = commits
    if branches:
        meta.pop("branches", None)
    if commits:
        meta.pop("commits", None)
    meta["updated"] = args.date or date.today().isoformat()

    target.write_text(
        render_front_matter(meta) + "\n" + loaded["body"].lstrip("\n"),
        encoding="utf-8",
    )

    result = {
        "ok": True,
        "path": str(target),
        "branch": branches,
        "commit": commits,
        "added_branch": added_branches,
        "added_commit": added_commits,
        "updated": meta["updated"],
        "next": "add the new content to the body, then run check",
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("front matter updated: " + str(target))
        if added_branches:
            print("added branch: " + ", ".join(added_branches))
        if added_commits:
            print("added commit: " + ", ".join(added_commits))
        print("updated: " + meta["updated"])
        print("next: add the new content to the body, then run check.")
    return 0


def collect_notes(notes_root):
    notes = []
    if not notes_root.is_dir():
        return notes
    for path in sorted(notes_root.rglob("*.md")):
        if not path.is_file():
            continue
        loaded = read_note(path)
        if loaded is None:
            continue
        meta = loaded["meta"]
        title_values = as_list(meta.get("title"))
        title = title_values[0] if title_values else path.stem
        date_values = as_list(meta.get("date"))
        notes.append({
            "path": str(path),
            "relative_path": str(path.relative_to(notes_root)),
            "title": title,
            "date": date_values[0] if date_values else "",
            "branches": as_list(meta.get("branch") or meta.get("branches")),
            "commits": as_list(meta.get("commit") or meta.get("commits")),
            "body": loaded["body"],
        })
    return notes


def cmd_list(args):
    paths = resolve_paths()
    if paths is None:
        print("error: not a git repository", file=sys.stderr)
        return 2

    keywords = [keyword.lower() for keyword in args.keyword if keyword.strip()]
    notes = collect_notes(paths["notes_root"])
    if keywords:
        filtered = []
        for note in notes:
            haystack = " ".join([
                note["title"],
                note["relative_path"],
                " ".join(note["branches"]),
                note["body"],
            ]).lower()
            if all(keyword in haystack for keyword in keywords):
                filtered.append(note)
        notes = filtered

    notes.sort(key=lambda item: (item["date"], item["relative_path"]), reverse=True)
    total = len(notes)
    if not args.all and args.limit >= 0:
        notes = notes[:args.limit]

    result = {
        "ok": True,
        "notes_root": str(paths["notes_root"]),
        "notes_root_exists": paths["notes_root"].is_dir(),
        "total_notes": total,
        "notes": [
            {
                "path": note["path"],
                "relative_path": note["relative_path"],
                "title": note["title"],
                "date": note["date"],
                "branch": note["branches"],
                "commit": note["commits"],
            }
            for note in notes
        ],
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        if not result["notes"]:
            print("No notes found in " + str(paths["notes_root"]))
            return 0
        print("Notes root: " + str(paths["notes_root"]))
        print("Notes (%d shown / %d):" % (len(notes), total))
        for note in notes:
            print("")
            print("- %s / %s" % (note["date"] or "no date", note["title"]))
            print("  path: " + note["path"])
            if note["branches"]:
                print("  branch: " + ", ".join(note["branches"]))
            if note["commits"]:
                print("  commit: " + ", ".join(note["commits"]))
    return 0


def bullet_warnings(body):
    warnings = []
    in_fence = False
    for number, line in enumerate(body.splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence or not stripped:
            continue
        if line[:1].isspace():
            continue
        if stripped.startswith("#") or stripped.startswith(">"):
            continue
        if re.match(r"^([-*+]|\d+[.)])\s+", stripped):
            continue
        if stripped.startswith("|"):
            continue
        warnings.append((number, line))
    return warnings


def cmd_check(args):
    paths = resolve_paths()
    if paths is None:
        print("error: not a git repository", file=sys.stderr)
        return 2
    target = resolve_note_path(args.path, paths)
    if target is None:
        print("error: note not found: " + args.path, file=sys.stderr)
        return 2
    loaded = read_note(target)
    if loaded is None:
        print("error: cannot read note: " + str(target), file=sys.stderr)
        return 2

    meta = loaded["meta"]
    body = loaded["body"]
    errors = []
    warnings = []

    if not meta:
        errors.append("front matter is missing")
    for key in ("title", "date", "branch", "commit"):
        if key not in meta:
            errors.append("front matter is missing '%s'" % key)
    title_values = as_list(meta.get("title"))
    title = title_values[0] if title_values else ""
    heading = ""
    for line in body.splitlines():
        match = re.match(r"^#\s+(.+?)\s*$", line)
        if match:
            heading = match.group(1).strip()
            break
    if title and heading and title != heading:
        warnings.append("front matter title and H1 differ: %r / %r" % (title, heading))
    if title and not heading:
        warnings.append("H1 heading is missing")
    if "date" in meta:
        date_value = as_list(meta.get("date"))
        if date_value and not re.match(r"^\d{4}-\d{2}-\d{2}$", date_value[0]):
            warnings.append("date is not YYYY-MM-DD: " + date_value[0])

    prose = bullet_warnings(body)
    if prose:
        warnings.append("%d non-bullet prose line(s) found" % len(prose))

    result = {
        "ok": not errors,
        "path": str(target),
        "errors": errors,
        "warnings": warnings,
        "prose_lines": [{"line": number, "text": text} for number, text in prose],
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("note: " + str(target))
        if errors:
            print("errors:")
            for error in errors:
                print("- " + error)
        else:
            print("front matter: ok")
        if warnings:
            print("warnings:")
            for warning in warnings:
                print("- " + warning)
            for item in prose[:10]:
                print("  line %d: %s" % (item["line"], item["text"]))
        else:
            print("warnings: none")
    return 0 if not errors else 1


def build_parser():
    parser = argparse.ArgumentParser(
        description="Create and update .usbharu notes."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    path_parser = subparsers.add_parser("path", help="Print the resolved notes root")
    path_parser.add_argument("--json", action="store_true")
    path_parser.set_defaults(func=cmd_path)

    new_parser = subparsers.add_parser("new", help="Create a new note")
    new_parser.add_argument("--title", required=True)
    new_parser.add_argument("--slug", default="")
    new_parser.add_argument("--folder", default="")
    new_parser.add_argument("--date", default="")
    new_parser.add_argument("--branch", action="append", default=[])
    new_parser.add_argument("--commit", action="append", default=[])
    new_parser.add_argument("--body-file", default="")
    new_parser.add_argument("--json", action="store_true")
    new_parser.set_defaults(func=cmd_new)

    context_parser = subparsers.add_parser(
        "context", help="Add the current branch/commit to an existing note"
    )
    context_parser.add_argument("path")
    context_parser.add_argument("--date", default="")
    context_parser.add_argument("--branch", action="append", default=[])
    context_parser.add_argument("--commit", action="append", default=[])
    context_parser.add_argument("--json", action="store_true")
    context_parser.set_defaults(func=cmd_context)

    list_parser = subparsers.add_parser("list", help="List notes")
    list_parser.add_argument("--keyword", action="append", default=[])
    list_parser.add_argument("--limit", type=int, default=20)
    list_parser.add_argument("--all", action="store_true")
    list_parser.add_argument("--json", action="store_true")
    list_parser.set_defaults(func=cmd_list)

    check_parser = subparsers.add_parser("check", help="Validate a note")
    check_parser.add_argument("path")
    check_parser.add_argument("--json", action="store_true")
    check_parser.set_defaults(func=cmd_check)

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
