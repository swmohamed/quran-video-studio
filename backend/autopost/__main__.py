"""python -m autopost [run|login|status|token] [--dry-run]   (run from backend/)

token: prints the saved refresh token, to paste into the TIKTOK_REFRESH_TOKEN GitHub secret."""
from __future__ import annotations

import json
import sys

from autopost import tiktok
from autopost.run import main as run_main


def cli() -> int:
    args = sys.argv[1:] or ["run"]
    if args[0] == "login":
        tok = tiktok.login()
        print(f"Logged in. Scopes: {tok.get('scope')}")
        return 0
    if args[0] == "token":
        print(json.loads(tiktok.TOKEN_FILE.read_text(encoding="utf-8"))["refresh_token"])
        return 0
    if args[0] == "status":
        print(tiktok.creator_info())
        return 0
    if args[0] == "run":
        return run_main(dry_run="--dry-run" in args)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(cli())
