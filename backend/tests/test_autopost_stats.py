"""Unit tests: daily TikTok stats file (mocked TikTok API). Run: python tests/test_autopost_stats.py"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, ".")

from autopost import stats, tiktok  # noqa: E402

tmp = Path(tempfile.mkdtemp())
stats.STATS_FILE = tmp / "stats.json"
tiktok.TOKEN_FILE = tmp / "tok.json"
tiktok.TOKEN_FILE.write_text(json.dumps({"scope": "user.info.basic,user.info.stats,video.list",
                                         "access_token": "x", "expires_at": 9e12}))


class R:
    status_code, content = 200, b"1"

    def __init__(self, body):
        self.body = body

    def json(self):
        return self.body


def run(user, pages):
    it = iter(pages)
    get = lambda *a, **k: R({"data": {"user": user}, "error": {"code": "ok"}})  # noqa: E731
    post = lambda *a, **k: R({"data": next(it), "error": {"code": "ok"}})  # noqa: E731
    with mock.patch("requests.get", get), mock.patch("requests.post", post):
        assert stats.main() == 0
    return json.loads(stats.STATS_FILE.read_text(encoding="utf-8"))


# day 1, two pages of videos
d = run({"follower_count": 10, "likes_count": 5},
        [{"videos": [{"id": 1, "title": "a", "view_count": 100}], "has_more": True, "cursor": 9},
         {"videos": [{"id": 2, "title": "b", "view_count": 7}], "has_more": False}])
assert len(d["latest"]["videos"]) == 2 and d["latest"]["change"] is None and d["error"] is None
d["history"][0]["date"] = "2000-01-01"
stats.STATS_FILE.write_text(json.dumps(d))

# day 2: change since day 1
d = run({"follower_count": 13, "likes_count": 9},
        [{"videos": [{"id": 1, "title": "a", "view_count": 150}, {"id": 3, "title": "c"}], "has_more": False}])
ch = d["latest"]["change"]
assert ch["user"]["follower_count"] == 3 and len(d["history"]) == 2
assert {"id": "1", "title": "a", "view_count": 50} == {k: v for k, v in ch["videos"][0].items() if v} | {"id": "1"}
assert ch["videos"][1]["new"] is True

# failure: last good numbers stay, error recorded, no exception
with mock.patch("requests.get", side_effect=OSError("down")), mock.patch("requests.post", side_effect=OSError("down")):
    assert stats.main() == 0
d = json.loads(stats.STATS_FILE.read_text(encoding="utf-8"))
assert "down" in d["error"] and len(d["history"]) == 2 and d["latest"]["user"]["follower_count"] == 13

# empty list -> note, not error
d = run({"follower_count": 13}, [{"videos": [], "has_more": False}])
assert d["error"] is None and "public videos" in d["note"]
print("ALL PASS")
