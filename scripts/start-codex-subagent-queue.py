#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR.parent) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR.parent))

from scripts.lib.wsl_queue import run_queue


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("-ConfigPath", required=True)
    parser.add_argument("-CodexExecutable", default="codex")
    parser.add_argument("-AsJson", action="store_true")
    args = parser.parse_args()

    result = run_queue(args.ConfigPath, codex_executable=args.CodexExecutable)
    if args.AsJson:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(f"Dispatch count: {result['dispatch_count']}")
        print(f"Completed count: {result['completed_count']}")
        print(f"State file: {result['state_file']}")
        print(f"Report file: {result['report_file']}")
    issue_statuses = [record.get("status") for record in result.get("issues", {}).values()]
    return 0 if issue_statuses and all(status == "completed" for status in issue_statuses) else 1


if __name__ == "__main__":
    raise SystemExit(main())
