"""Try PseudoCheck without a chat: ``python -m pseudocheck program.txt``.

    python -m pseudocheck program.txt --input 5 --input -1
    python -m pseudocheck program.txt --json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from . import checker


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pseudocheck",
                                     description="Check a CAIE pseudocode file.")
    parser.add_argument("source", type=Path, help="file containing pseudocode")
    parser.add_argument("--input", action="append", dest="inputs",
                        help="one INPUT value or argument (repeatable)")
    parser.add_argument("--file", action="append", default=[], metavar="NAME=PATH",
                        help="text file to create before running (repeatable)")
    parser.add_argument("--json", action="store_true", help="print the full tool result")
    args = parser.parse_args(argv)

    files = None
    if args.file:
        files = {}
        for item in args.file:
            name, _, path = item.partition("=")
            files[name] = Path(path).read_text(encoding="utf-8-sig")
    result = checker.check(args.source.read_text(encoding="utf-8-sig"), args.inputs, files)

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else result["report"])
    return 0 if result["action"] in ("executed", "need_input", "need_params") else 1


if __name__ == "__main__":
    raise SystemExit(main())
