"""Start the local service:  python -m overstay.api [--db var/overstay.db] [--port 8000]"""

import argparse
import os
import sys
from pathlib import Path

import uvicorn

from ..storage import StorageError
from .app import create_app

ROOT = Path(__file__).resolve().parents[2]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="overstay.api", description="Local Overstay service.")
    parser.add_argument("--db", default=os.environ.get("OVERSTAY_DB", "var/overstay.db"))
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--static", default=str(ROOT / "frontend" / "dist"),
                        help="built user interface to serve, if present")
    args = parser.parse_args(argv)
    try:
        app = create_app(args.db, args.static)
    except StorageError as error:
        print(f"STORAGE_ERROR: {error}", file=sys.stderr)
        return 2
    # The address is fixed: this service has no authentication.
    print(f"Overstay on http://127.0.0.1:{args.port}  (Ctrl+C to stop)", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
