#!/usr/bin/env python3
"""Fetch InfiniteTalk source at the commit pinned in the manifest.

Default: git clone + checkout of the pinned commit.
--from-zip: extract the committed InfiniteTalk-main.zip (its archive comment
must equal the pinned commit); useful when GitHub is unreachable.
Downloads no weights.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = json.loads((ROOT / "studio_ai_lab" / "infinitetalk_manifest.json").read_text())
UPSTREAM = MANIFEST["upstream"]


def from_git(dest: Path) -> None:
    subprocess.run(["git", "clone", "--no-checkout", UPSTREAM["repo_url"], str(dest)], check=True)
    subprocess.run(["git", "-C", str(dest), "checkout", "--detach", UPSTREAM["commit"]], check=True)
    head = subprocess.run(
        ["git", "-C", str(dest), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    if head != UPSTREAM["commit"]:
        raise SystemExit(f"Checked out {head}, expected {UPSTREAM['commit']}")


def from_zip(dest: Path, archive: Path) -> None:
    with zipfile.ZipFile(archive) as bundle:
        comment = bundle.comment.decode().strip()
        if comment != UPSTREAM["commit"]:
            raise SystemExit(f"Archive commit {comment!r} != pinned {UPSTREAM['commit']}")
        with tempfile.TemporaryDirectory() as tmp:
            for member in bundle.infolist():
                target = (Path(tmp) / member.filename).resolve()
                if not target.is_relative_to(Path(tmp).resolve()):
                    raise SystemExit("Unsafe path in archive")
            bundle.extractall(tmp)
            (root,) = [p for p in Path(tmp).iterdir() if p.is_dir()]
            shutil.move(str(root), str(dest))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, default=ROOT / "engines" / "infinitetalk" / "src")
    parser.add_argument("--from-zip", type=Path, nargs="?", const=ROOT / UPSTREAM["fallback_archive"])
    args = parser.parse_args()
    if args.dest.exists():
        print(f"{args.dest} already exists; remove it to re-fetch.", file=sys.stderr)
        return 1
    args.dest.parent.mkdir(parents=True, exist_ok=True)
    if args.from_zip:
        from_zip(args.dest, args.from_zip)
    else:
        from_git(args.dest)
    (args.dest / ".pinned_commit").write_text(UPSTREAM["commit"] + "\n")
    print(f"InfiniteTalk {UPSTREAM['commit']} ready at {args.dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
