#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR.parent) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR.parent))

from scripts.lib.wsl_parent import build_parent_session_scaffold


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("-SpecPath", required=True)
    parser.add_argument("-AsJson", action="store_true")
    args = parser.parse_args()

    result = build_parent_session_scaffold(args.SpecPath)
    if args.AsJson:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print("Prepared parent-session run scaffold.")
        print(f"Workspace root: {result['workspace_root']}")
        print(f"Output dir: {result['output_dir']}")
        print(f"Manifest: {result['manifest_file']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
