"""python -m autopost [run|login|status|stats|token|login-url|login-code CODE] [--dry-run] [--skip-pending] [--post-pending]   (run from backend/)

--skip-pending: drop the video waiting for a Telegram answer (say its message was deleted) and make a new one.

--post-pending: post the video waiting for a Telegram answer now, as if you pressed Post.

login-url / login-code: two-step login for GitHub Actions (no local install), see README.

stats: saves followers and per-video views to data/stats.json (never fails the run).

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
    if args[0] == "login-url":
        print("Open this link, approve, then copy the address of the page it lands on:\n" + tiktok.login_url())
        print("\nIf the link shows client_key=*** GitHub hid it because TIKTOK_CLIENT_KEY is a secret: delete that\n"
              "secret and add TIKTOK_CLIENT_KEY under the Variables tab instead (the client key is not secret).")
        return 0
    if args[0] == "login-code" and len(args) > 1:
        tok = tiktok.login_with_code(args[1])
        print(f"Logged in. Scopes: {tok.get('scope')}")
        return 0
    if args[0] == "token":
        print(json.loads(tiktok.TOKEN_FILE.read_text(encoding="utf-8"))["refresh_token"])
        return 0
    if args[0] == "status":
        print(tiktok.creator_info())
        return 0
    if args[0] == "stats":
        from autopost.stats import main as stats_main
        return stats_main()
    if args[0] == "run":
        return run_main(dry_run="--dry-run" in args, skip_pending="--skip-pending" in args,
                        post_pending="--post-pending" in args)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(cli())
