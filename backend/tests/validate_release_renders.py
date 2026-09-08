"""Opt-in real Quran export validation. Run from backend after unit tests.

Uses cached/real recitation (never synthetic Quran audio), exercises the public
render API, checks every stream, decodes output frames and preserves a report.
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, ".")
from fastapi.testclient import TestClient
from app.main import app
from app.core.config import ROOT
from app.core.ffmpeg import tools
from app.models.schemas import RenderRequest

client = TestClient(app)
destination = ROOT / "temp" / "release-validation"
destination.mkdir(parents=True, exist_ok=True)
cases = [
    ("vertical-timeline", dict(surah=89, fromAyah=6, toAyah=8, platform="tiktok", withLight=True,
        background={"clips": [
            {"id": "a", "sourceId": "ocean", "trimStart": 1, "trimEnd": 3},
            {"id": "b", "sourceId": "dawn", "trimStart": 2, "trimEnd": 4},
        ], "crossfade": True, "transitionDuration": 0.5})),
    ("landscape", dict(surah=89, fromAyah=7, toAyah=7, platform="youtube")),
    ("square", dict(surah=89, fromAyah=7, toAyah=7, platform="square", archivalMaster=True)),
    ("uhd", dict(surah=89, fromAyah=7, toAyah=7, platform="shorts", resolution="uhd")),
    ("reels-still", dict(surah=89, fromAyah=7, toAyah=7, platform="reels",
        background={"id": "stock-pexels-210186"})),
    ("portrait-controls", dict(surah=89, fromAyah=7, toAyah=7, platform="portrait",
        text={"arabic": {"size": 56, "offsetX": 3, "offsetY": -5},
              "translation": {"size": 32, "offsetY": 6}, "outline": True})),
]
report = []
for name, values in cases:
    print(f"START {name}", flush=True)
    request = RenderRequest(**values)
    response = client.post("/api/render", json=request.model_dump())
    response.raise_for_status()
    job_id = response.json()["jobId"]
    previous, last_log = 0, None
    deadline = time.monotonic() + 900
    while time.monotonic() < deadline:
        snapshot = client.get(f"/api/render/{job_id}").json()
        assert snapshot["progress"] >= previous, snapshot
        previous = snapshot["progress"]
        log = (snapshot["stage"], int(previous * 10))
        if log != last_log:
            print(name, snapshot["stage"], round(previous, 2), flush=True)
            last_log = log
        if snapshot["state"] in ("succeeded", "failed", "canceled"):
            break
        time.sleep(0.5)
    else:
        client.post(f"/api/render/{job_id}/cancel")
        raise AssertionError(f"Timed out: {name}")
    assert snapshot["state"] == "succeeded", snapshot
    result = snapshot["result"]
    media = ROOT / result["path"]
    probe = tools.probe_json(media)
    v = next(s for s in probe["streams"] if s["codec_type"] == "video")
    assert v["sample_aspect_ratio"] == "1:1", v
    assert v["color_range"] == "tv", v
    assert client.get(f"/api/render/{job_id}/download", headers={"Range": "bytes=0-1023"}).status_code in (200, 206)
    frames = []
    times = [0, result["duration"] / 2, max(0, result["duration"] - 0.1)]
    for i, instant in enumerate(times):
        frame = destination / f"{name}-{i}.png"
        decoded = tools.run(["-ss", str(instant), "-i", str(media), "-frames:v", "1", "-y", str(frame)])
        assert decoded.returncode == 0 and frame.exists(), decoded.stderr
        frames.append(str(frame))
    for key in ("lightFilename", "dualFilename", "masterFilename"):
        if key in result:
            extra = tools.probe_json(ROOT / "output" / result[key])
            if key == "masterFilename":
                assert extra["streams"][0]["codec_name"] == "prores"
            if key == "dualFilename":
                assert len([s for s in extra["streams"] if s["codec_type"] == "video"]) == 2
            if key == "lightFilename":
                frame = destination / "light-frame.png"
                decoded = tools.run(["-ss", "0.5", "-i", str(ROOT / "output" / result[key]), "-frames:v", "1", "-y", str(frame)])
                assert decoded.returncode == 0 and frame.exists()
    report.append({"name": name, "request": request.model_dump(), "result": result, "video": v, "frames": frames})
    (destination / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"PASS {name}: {result['resolution']} {result['duration']}s", flush=True)
print(f"PASS all {len(report)} real Quran renders: {destination}", flush=True)
