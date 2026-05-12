# Git Object Explorer (`gitx`)

A zero-dependency Python CLI tool that reads Git objects directly from `.git/objects`, decompresses them, and pretty-prints their contents. No Git commands are invoked — everything is parsed from raw files.

## Installation

```bash
pip install -e .
```

This installs the `gitx` command globally.

## Usage

```
gitx <command> [options]
```

Run `gitx --help` for the full list of commands.

---

## Commands

### `gitx inspect <ref>`

Read and pretty-print any Git object (blob, tree, commit, or tag).

Accepts a full SHA, an abbreviated SHA (minimum 4 chars), or a ref like `HEAD`, a branch name, or a tag name.

**Inspect a commit:**

```bash
$ gitx inspect HEAD
```

```
Type: commit

Tree:    a1b2c3d4e5f6...
Parent:  d4e5f6a7b8c9...
Author:  John Doe <john@example.com> 1700000000 +0000
Commit:  John Doe <john@example.com> 1700000000 +0000

Message:
Fix flaky celerybeat test
```

**Inspect a tree:**

```bash
$ gitx inspect b5efe9
```

```
Type: tree

  100644  blob      ee191ae7a9  pyproject.toml
  40000   tree      e530bddf57  src
```

**Inspect a blob (file contents):**

```bash
$ gitx inspect 039c44
```

```
Type: blob

"""CLI entry point for gitx."""

import argparse
import sys
...
```

**Inspect an annotated tag:**

```bash
$ gitx inspect v1.0
```

```
Type: tag

Object:  6280fc6360af...
Type:    commit
Tag:     v1.0
Tagger:  John Doe <john@example.com> 1700000000 +0000

Message:
Release v1.0
```

---

### `gitx tree [ref]`

Recursively print the file tree of a commit (or a tree object directly). Defaults to `HEAD`.

```bash
$ gitx tree
```

```
Tree b5efe95778
├── pyproject.toml  ee191ae7
└── src/  e530bddf
    ├── gitx.egg-info/  512ecc29
    │   ├── PKG-INFO  5cd9aa82
    │   ├── SOURCES.txt  857cae3c
    │   ├── dependency_links.txt  8b137891
    │   ├── entry_points.txt  c87783a2
    │   └── top_level.txt  d128e46d
    └── gitx/  5d433cfa
        ├── __init__.py  e69de29b
        ├── cli.py  039c444e
        └── objects.py  2e076569
```

Directories are shown with `/` and rendered in cyan. Each entry includes its abbreviated SHA.

---

### `gitx log [ref] [-n COUNT]`

Show a linear commit log starting from the given ref. Defaults to `HEAD`, max 10 commits.

```bash
$ gitx log -n 5
```

```
6280fc6360  Muhammad Anas — feat: add Git Object Explorer
a1b2c3d4e5  Muhammad Anas — initial project setup
```

Each line shows the abbreviated SHA, author name, and first line of the commit message.

**Options:**

| Flag | Description |
|------|-------------|
| `-n`, `--count` | Maximum number of commits to show (default: 10) |

---

### `gitx graph [ref] [-n COUNT]`

Render an ASCII commit graph. Merge commits are highlighted with a different marker. Defaults to `HEAD`, max 15 commits.

```bash
$ gitx graph -n 10
```

```
  ●  6280fc63  feat: add Git Object Explorer
  │
  ●  a1b2c3d4  initial project setup
  │
  ●  d4e5f6a7  Merge branch 'feature/auth'
  │
  ●  b8c9d0e1  add login endpoint
```

- Green `●` = regular commit
- Red `●` = merge commit (multiple parents)

**Options:**

| Flag | Description |
|------|-------------|
| `-n`, `--count` | Maximum number of commits to show (default: 15) |

---

### `gitx resolve <ref>`

Resolve any ref to its full 40-character SHA. Useful for scripting or verifying what a ref points to.

```bash
$ gitx resolve HEAD
6280fc6360afd0bd18aa81e0a1fd28c366a7f5c0

$ gitx resolve main
6280fc6360afd0bd18aa81e0a1fd28c366a7f5c0

$ gitx resolve 6280fc
6280fc6360afd0bd18aa81e0a1fd28c366a7f5c0
```

Supports: `HEAD`, branch names, tag names, abbreviated SHAs (min 4 chars), and full SHAs.

---

## Supported Object Types

| Type | Description |
|------|-------------|
| **blob** | File contents — displayed as text (or marked as binary) |
| **tree** | Directory listing — shows mode, type, SHA, and filename |
| **commit** | Commit metadata — tree, parents, author, committer, message |
| **tag** | Annotated tag — target object, tag name, tagger, message |

## Ref Resolution

`gitx` can resolve these ref formats to a SHA:

- `HEAD`
- Branch names (e.g. `main`, `feature/auth`)
- Tag names (e.g. `v1.0`)
- Full 40-char SHA
- Abbreviated SHA (minimum 4 characters)
- Packed refs (from `.git/packed-refs`)

## How It Works

1. **Find `.git`** — walks up from the current directory
2. **Resolve ref** — follows symbolic refs (`ref: refs/heads/main`) and checks `packed-refs`
3. **Locate object** — maps SHA to `.git/objects/<first-2-chars>/<rest>`
4. **Decompress** — uses `zlib.decompress()` on the raw file
5. **Parse header** — reads `<type> <size>\0` prefix
6. **Parse content** — type-specific parsing (text for blobs/commits/tags, binary for trees)

## Requirements

- Python 3.9+
- No external dependencies (stdlib only: `zlib`, `argparse`, `pathlib`)

## Limitations

- Reads **loose objects** only (not packfiles). Objects that have been garbage-collected into `.git/objects/pack/` won't be found.
- Does not write or modify any Git data — read-only by design.
