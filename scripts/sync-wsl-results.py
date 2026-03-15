#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path


EXCLUDED_PARTS = {"test-output", "__pycache__"}
EXCLUDED_SUFFIXES = {".pyc"}
METADATA_PATH = Path("test-output/wsl-sync.json")


def is_excluded(relative_path: Path) -> bool:
    return any(part in EXCLUDED_PARTS for part in relative_path.parts) or relative_path.suffix in EXCLUDED_SUFFIXES


def load_default_target(repo_root: Path) -> Path:
    metadata_file = repo_root / METADATA_PATH
    if not metadata_file.exists():
        raise SystemExit(
            "No sync metadata found. Run setup from the Windows workspace first or pass --target explicitly."
        )
    data = json.loads(metadata_file.read_text(encoding="utf-8"))
    target_value = str(data.get("original_workspace") or "").strip()
    if not target_value:
        raise SystemExit("Sync metadata is missing original_workspace.")
    return Path(target_value).expanduser().resolve()


def gather_source_files(source_root: Path) -> set[Path]:
    files: set[Path] = set()
    for path in source_root.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(source_root)
        if is_excluded(relative):
            continue
        files.add(relative)
    return files


def sync_workspace(source_root: Path, target_root: Path, mirror: bool) -> dict[str, int]:
    copied = 0
    deleted = 0
    source_files = gather_source_files(source_root)

    for relative in source_files:
        source = source_root / relative
        target = target_root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        copied += 1

    if mirror and target_root.exists():
        for path in sorted(target_root.rglob("*"), reverse=True):
            relative = path.relative_to(target_root)
            if is_excluded(relative):
                continue
            source = source_root / relative
            if path.is_file() and not source.exists():
                path.unlink()
                deleted += 1
            elif path.is_dir() and not source.exists():
                try:
                    path.rmdir()
                    deleted += 1
                except OSError:
                    pass

    return {"copied": copied, "deleted": deleted}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default=".")
    parser.add_argument("--target")
    parser.add_argument("--no-mirror", action="store_true")
    args = parser.parse_args()

    source_root = Path(args.source).resolve()
    if str(source_root).startswith("/mnt/"):
        raise SystemExit("sync-wsl-results must run from the WSL filesystem copy, not from /mnt/...")

    target_root = Path(args.target).expanduser().resolve() if args.target else load_default_target(source_root)
    result = sync_workspace(source_root, target_root, mirror=not args.no_mirror)
    print(json.dumps({"source": str(source_root), "target": str(target_root), **result}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
