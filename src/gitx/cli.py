"""CLI entry point for gitx."""

import argparse
import sys

from gitx.objects import (
    GitObjectError,
    entry_kind,
    find_git_dir,
    full_sha,
    parse_blob,
    parse_commit,
    parse_tag,
    parse_tree,
    read_object,
    resolve_ref,
    walk_commits,
)

# ── ANSI helpers ───────────────────────────────────────────────────────────

BOLD = "\033[1m"
DIM = "\033[2m"
YELLOW = "\033[33m"
GREEN = "\033[32m"
CYAN = "\033[36m"
RED = "\033[31m"
RESET = "\033[0m"


def _supports_color() -> bool:
    return hasattr(sys.stdout, "isatty") and sys.stdout.isatty()


def _c(code: str, text: str) -> str:
    return f"{code}{text}{RESET}" if _supports_color() else text


# ── Formatters ─────────────────────────────────────────────────────────────


def fmt_inspect(sha: str, obj_type: str, content: bytes) -> str:
    """Pretty-print any Git object."""
    lines = [f"{_c(BOLD, 'Type:')} {_c(YELLOW, obj_type)}", ""]

    if obj_type == "blob":
        blob_text = parse_blob(content)
        lines.append(blob_text)

    elif obj_type == "tree":
        entries = parse_tree(content)
        for e in entries:
            kind = entry_kind(e["mode"])
            mode = _c(DIM, e["mode"].ljust(6))
            sha_short = _c(DIM, e["sha"][:10])
            kind_colored = _c(CYAN, kind.ljust(8)) if kind == "tree" else kind.ljust(8)
            lines.append(f"  {mode}  {kind_colored}  {sha_short}  {e['name']}")

    elif obj_type == "commit":
        c = parse_commit(content)
        lines.append(f"{_c(BOLD, 'Tree:')}    {c['tree']}")
        for p in c["parents"]:
            lines.append(f"{_c(BOLD, 'Parent:')}  {p}")
        if c["author"]:
            lines.append(f"{_c(BOLD, 'Author:')}  {c['author']}")
        if c["committer"]:
            lines.append(f"{_c(BOLD, 'Commit:')}  {c['committer']}")
        lines.append("")
        lines.append(f"{_c(BOLD, 'Message:')}")
        lines.append(c["message"])

    elif obj_type == "tag":
        t = parse_tag(content)
        lines.append(f"{_c(BOLD, 'Object:')}  {t['object']}")
        lines.append(f"{_c(BOLD, 'Type:')}    {t['type']}")
        lines.append(f"{_c(BOLD, 'Tag:')}     {t['tag']}")
        if t["tagger"]:
            lines.append(f"{_c(BOLD, 'Tagger:')}  {t['tagger']}")
        lines.append("")
        lines.append(f"{_c(BOLD, 'Message:')}")
        lines.append(t["message"])

    else:
        lines.append(f"(unknown object type: {obj_type})")
        lines.append(content.decode("utf-8", errors="replace"))

    return "\n".join(lines)


def fmt_tree_recursive(
    sha: str, git_dir, prefix: str = "", name: str = ""
) -> list[str]:
    """Recursively render a tree, similar to `git ls-tree -r --name-only`."""
    obj_type, content = read_object(sha, git_dir)
    if obj_type != "tree":
        return [f"{prefix}{name}"]

    entries = parse_tree(content)
    lines = []
    for i, e in enumerate(entries):
        is_last = i == len(entries) - 1
        connector = "└── " if is_last else "├── "
        child_prefix = prefix + ("    " if is_last else "│   ")

        kind = entry_kind(e["mode"])
        sha_short = _c(DIM, e["sha"][:8])

        if kind == "tree":
            label = _c(CYAN + BOLD, e["name"] + "/")
            lines.append(f"{prefix}{connector}{label}  {sha_short}")
            lines.extend(
                fmt_tree_recursive(e["sha"], git_dir, child_prefix, e["name"])
            )
        else:
            lines.append(f"{prefix}{connector}{e['name']}  {sha_short}")

    return lines


def fmt_log(commits: list[dict]) -> str:
    """Format a commit log."""
    lines = []
    for c in commits:
        sha = _c(YELLOW, c["sha"][:10])
        msg = c["message"]
        author = c.get("author", "")
        # Extract just the name from "Name <email> timestamp tz"
        if author:
            author = author.split("<")[0].strip()
        lines.append(f"{sha}  {_c(DIM, author + ' —') if author else ''} {msg}")
    return "\n".join(lines)


def fmt_graph(commits: list[dict]) -> str:
    """Render a simple ASCII commit graph."""
    if not commits:
        return "(no commits)"

    lines = []
    sha_set = {c["sha"] for c in commits}

    for i, c in enumerate(commits):
        sha_short = _c(YELLOW, c["sha"][:8])
        is_merge = len(c["parents"]) > 1
        is_last = i == len(commits) - 1

        if is_merge:
            marker = _c(RED, "●")
            branch = "├─┤"
        else:
            marker = _c(GREEN, "●")
            branch = "│" if not is_last else " "

        lines.append(f"  {marker}  {sha_short}  {c['message']}")
        if not is_last:
            lines.append(f"  {_c(DIM, '│')}")

    return "\n".join(lines)


# ── Commands ───────────────────────────────────────────────────────────────


def cmd_inspect(args):
    git_dir = find_git_dir()
    sha = resolve_ref(args.ref, git_dir)
    sha = full_sha(sha, git_dir)
    obj_type, content = read_object(sha, git_dir)
    print(fmt_inspect(sha, obj_type, content))


def cmd_tree(args):
    git_dir = find_git_dir()
    sha = resolve_ref(args.ref, git_dir)
    sha = full_sha(sha, git_dir)

    obj_type, content = read_object(sha, git_dir)
    # If it's a commit, use its tree
    if obj_type == "commit":
        c = parse_commit(content)
        sha = c["tree"]

    header = f"{_c(BOLD, 'Tree')} {_c(DIM, sha[:10])}"
    print(header)
    for line in fmt_tree_recursive(sha, git_dir):
        print(line)


def cmd_log(args):
    git_dir = find_git_dir()
    sha = resolve_ref(args.ref, git_dir)
    sha = full_sha(sha, git_dir)
    commits = walk_commits(sha, git_dir, max_count=args.count)
    print(fmt_log(commits))


def cmd_graph(args):
    git_dir = find_git_dir()
    sha = resolve_ref(args.ref, git_dir)
    sha = full_sha(sha, git_dir)
    commits = walk_commits(sha, git_dir, max_count=args.count)
    print(fmt_graph(commits))


def cmd_resolve(args):
    git_dir = find_git_dir()
    sha = resolve_ref(args.ref, git_dir)
    sha = full_sha(sha, git_dir)
    print(sha)


# ── Main ───────────────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(
        prog="gitx",
        description="Git Object Explorer — inspect raw Git objects",
    )
    sub = parser.add_subparsers(dest="command")

    # inspect
    p_inspect = sub.add_parser(
        "inspect", help="Read and pretty-print a Git object"
    )
    p_inspect.add_argument(
        "ref", help="SHA (full or abbreviated) or ref (HEAD, branch, tag)"
    )
    p_inspect.set_defaults(func=cmd_inspect)

    # tree
    p_tree = sub.add_parser(
        "tree", help="Recursively print a tree (or the tree of a commit)"
    )
    p_tree.add_argument("ref", nargs="?", default="HEAD", help="SHA or ref (default: HEAD)")
    p_tree.set_defaults(func=cmd_tree)

    # log
    p_log = sub.add_parser("log", help="Show commit log")
    p_log.add_argument("ref", nargs="?", default="HEAD", help="Start ref (default: HEAD)")
    p_log.add_argument("-n", "--count", type=int, default=10, help="Max commits (default: 10)")
    p_log.set_defaults(func=cmd_log)

    # graph
    p_graph = sub.add_parser("graph", help="Render ASCII commit graph")
    p_graph.add_argument("ref", nargs="?", default="HEAD", help="Start ref (default: HEAD)")
    p_graph.add_argument("-n", "--count", type=int, default=15, help="Max commits (default: 15)")
    p_graph.set_defaults(func=cmd_graph)

    # resolve
    p_resolve = sub.add_parser("resolve", help="Resolve a ref to a full SHA")
    p_resolve.add_argument("ref", help="Ref to resolve (HEAD, branch, tag, SHA prefix)")
    p_resolve.set_defaults(func=cmd_resolve)

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(1)

    try:
        args.func(args)
    except GitObjectError as exc:
        print(f"{_c(RED, 'error:')} {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
