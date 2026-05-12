"""Core Git object reading, decompression, and parsing."""

import os
import zlib
from pathlib import Path


class GitObjectError(Exception):
    """Raised when a Git object cannot be read or parsed."""


def find_git_dir(start: Path | None = None) -> Path:
    """Walk up from `start` (default: cwd) to find a .git directory."""
    current = start or Path.cwd()
    while True:
        candidate = current / ".git"
        if candidate.is_dir():
            return candidate
        parent = current.parent
        if parent == current:
            raise GitObjectError("Not inside a Git repository")
        current = parent


def read_object(sha: str, git_dir: Path | None = None) -> tuple[str, bytes]:
    """Read and decompress a loose Git object.

    Returns (object_type, raw_content).
    Also handles packfiles? No — MVP: loose objects only.
    """
    git_dir = git_dir or find_git_dir()

    if len(sha) < 4:
        raise GitObjectError("SHA must be at least 4 characters")

    # Support abbreviated SHAs
    prefix, rest = sha[:2], sha[2:]
    obj_dir = git_dir / "objects" / prefix

    if not obj_dir.is_dir():
        raise GitObjectError(f"Object not found: {sha}")

    matches = [f.name for f in obj_dir.iterdir() if f.name.startswith(rest)]

    if len(matches) == 0:
        raise GitObjectError(f"Object not found: {sha}")
    if len(matches) > 1:
        raise GitObjectError(
            f"Ambiguous SHA prefix '{sha}' — matches: "
            + ", ".join(prefix + m for m in matches)
        )

    obj_path = obj_dir / matches[0]
    raw = obj_path.read_bytes()

    try:
        data = zlib.decompress(raw)
    except zlib.error as exc:
        raise GitObjectError(f"Failed to decompress object {sha}: {exc}") from exc

    # Git object format: "<type> <size>\0<content>"
    null_idx = data.index(b"\x00")
    header = data[:null_idx].decode("ascii")
    content = data[null_idx + 1 :]

    obj_type, size_str = header.split(" ", 1)
    size = int(size_str)

    if len(content) != size:
        raise GitObjectError(
            f"Size mismatch for {sha}: header says {size}, got {len(content)}"
        )

    return obj_type, content


def full_sha(sha: str, git_dir: Path | None = None) -> str:
    """Expand an abbreviated SHA to the full 40-char hex string."""
    git_dir = git_dir or find_git_dir()
    prefix, rest = sha[:2], sha[2:]
    obj_dir = git_dir / "objects" / prefix

    if not obj_dir.is_dir():
        raise GitObjectError(f"Object not found: {sha}")

    matches = [f.name for f in obj_dir.iterdir() if f.name.startswith(rest)]
    if len(matches) == 0:
        raise GitObjectError(f"Object not found: {sha}")
    if len(matches) > 1:
        raise GitObjectError(f"Ambiguous SHA prefix: {sha}")

    return prefix + matches[0]


# ── Parsers ────────────────────────────────────────────────────────────────

def parse_blob(content: bytes) -> str:
    """Return a human-readable representation of a blob."""
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return f"(binary data, {len(content)} bytes)"
    return text


def parse_tree(content: bytes) -> list[dict]:
    """Parse a tree object into a list of entries.

    Each entry: {mode, name, sha}
    """
    entries = []
    i = 0
    while i < len(content):
        # Format: "<mode> <name>\0<20-byte SHA>"
        space_idx = content.index(b" ", i)
        mode = content[i:space_idx].decode("ascii")
        null_idx = content.index(b"\x00", space_idx)
        name = content[space_idx + 1 : null_idx].decode("utf-8")
        sha_bytes = content[null_idx + 1 : null_idx + 21]
        sha = sha_bytes.hex()
        entries.append({"mode": mode, "name": name, "sha": sha})
        i = null_idx + 21
    return entries


def entry_kind(mode: str) -> str:
    """Return a human-friendly kind from a tree entry mode."""
    if mode == "40000":
        return "tree"
    if mode.startswith("10"):
        return "blob"
    if mode == "120000":
        return "symlink"
    if mode == "160000":
        return "submodule"
    return mode


def parse_commit(content: bytes) -> dict:
    """Parse a commit object into its components."""
    text = content.decode("utf-8")
    lines = text.split("\n")

    result: dict = {
        "tree": None,
        "parents": [],
        "author": None,
        "committer": None,
        "message": "",
        "gpgsig": None,
    }

    i = 0
    in_gpgsig = False
    gpgsig_lines: list[str] = []

    while i < len(lines):
        line = lines[i]

        # Handle multi-line GPG signature
        if in_gpgsig:
            gpgsig_lines.append(line)
            if line.strip() == "-----END PGP SIGNATURE-----":
                in_gpgsig = False
                result["gpgsig"] = "\n".join(gpgsig_lines)
            i += 1
            continue

        if line == "":
            # Rest is the commit message
            result["message"] = "\n".join(lines[i + 1 :]).strip()
            break

        if line.startswith("tree "):
            result["tree"] = line[5:]
        elif line.startswith("parent "):
            result["parents"].append(line[7:])
        elif line.startswith("author "):
            result["author"] = line[7:]
        elif line.startswith("committer "):
            result["committer"] = line[10:]
        elif line.startswith("gpgsig "):
            in_gpgsig = True
            gpgsig_lines.append(line[7:])

        i += 1

    return result


def parse_tag(content: bytes) -> dict:
    """Parse an annotated tag object."""
    text = content.decode("utf-8")
    lines = text.split("\n")

    result: dict = {
        "object": None,
        "type": None,
        "tag": None,
        "tagger": None,
        "message": "",
    }

    i = 0
    while i < len(lines):
        line = lines[i]
        if line == "":
            result["message"] = "\n".join(lines[i + 1 :]).strip()
            break
        if line.startswith("object "):
            result["object"] = line[7:]
        elif line.startswith("type "):
            result["type"] = line[5:]
        elif line.startswith("tag "):
            result["tag"] = line[4:]
        elif line.startswith("tagger "):
            result["tagger"] = line[7:]
        i += 1

    return result


# ── Ref resolution ─────────────────────────────────────────────────────────

def resolve_ref(ref: str, git_dir: Path | None = None) -> str:
    """Resolve a symbolic ref (HEAD, branch name, tag) to a SHA.

    Supports:
      - HEAD
      - refs/heads/<branch>
      - branch name shorthand (looks in refs/heads/, then refs/tags/)
      - full 40-char or abbreviated SHA (returned as-is)
    """
    git_dir = git_dir or find_git_dir()

    # Already looks like a SHA?
    if all(c in "0123456789abcdef" for c in ref.lower()) and len(ref) >= 4:
        return ref

    # Try reading as a file under git_dir
    candidates = [
        git_dir / ref,
        git_dir / "refs" / "heads" / ref,
        git_dir / "refs" / "tags" / ref,
    ]

    for path in candidates:
        if path.is_file():
            text = path.read_text().strip()
            # Could be a symbolic ref: "ref: refs/heads/main"
            if text.startswith("ref: "):
                return resolve_ref(text[5:], git_dir)
            return text

    # Try packed-refs
    packed_refs = git_dir / "packed-refs"
    if packed_refs.is_file():
        for line in packed_refs.read_text().splitlines():
            if line.startswith("#") or line.startswith("^"):
                continue
            parts = line.split()
            if len(parts) == 2:
                sha, name = parts
                if name == ref or name == f"refs/heads/{ref}" or name == f"refs/tags/{ref}":
                    return sha

    raise GitObjectError(f"Cannot resolve ref: {ref}")


# ── Commit graph ───────────────────────────────────────────────────────────

def walk_commits(sha: str, git_dir: Path | None = None, max_count: int = 20) -> list[dict]:
    """Walk the commit history starting from `sha`, returning a list of commits.

    Each entry has: sha, tree, parents, author, message (first line).
    """
    git_dir = git_dir or find_git_dir()
    visited = set()
    queue = [sha]
    commits = []

    while queue and len(commits) < max_count:
        current = queue.pop(0)
        if current in visited:
            continue
        visited.add(current)

        obj_type, content = read_object(current, git_dir)
        if obj_type != "commit":
            continue

        parsed = parse_commit(content)
        first_line = parsed["message"].split("\n", 1)[0] if parsed["message"] else ""
        commits.append({
            "sha": current,
            "tree": parsed["tree"],
            "parents": parsed["parents"],
            "author": parsed["author"],
            "message": first_line,
        })
        queue.extend(parsed["parents"])

    return commits
