import argparse
import json
import os
import sys
from pathlib import Path

from fillguard.diagnostics import bench, demo, fuzz
from fillguard.httpapi import serve
from fillguard.workbench import Workbench


def main():
    parser = argparse.ArgumentParser(prog="fillguard")
    parser.add_argument(
        "--db",
        type=Path,
        default=Path(os.environ.get("FILLGUARD_DB", "fill.db")),
    )
    commands = parser.add_subparsers(dest="cmd", required=True)
    commands.add_parser("demo")
    op = commands.add_parser("op")
    op.add_argument("action")
    op.add_argument("data", nargs="?", default="{}")
    commands.add_parser("bench")
    commands.add_parser("fuzz")
    serve_p = commands.add_parser("serve")
    serve_p.add_argument("--host", default="127.0.0.1")
    serve_p.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()

    if args.cmd == "demo":
        result = demo(str(args.db))
    elif args.cmd == "op":
        workbench = Workbench(args.db)
        try:
            result = workbench.execute(args.action, json.loads(args.data))
        finally:
            workbench.close()
    elif args.cmd == "bench":
        result = bench()
    elif args.cmd == "fuzz":
        result = fuzz()
    else:
        serve(args.db, host=args.host, port=args.port)
        return 0

    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
