"""Opt-in pixel audit of real exports; run from backend with the app's venv.

Captures the actual job's PNG inputs and the exact production composition before
RGB->YUV and before H.264. Uses real Quran recitation through the public API.
Artifacts go to temp/export-quality/<case>; no production settings are changed.
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
from PIL import Image, ImageFilter
from fastapi.testclient import TestClient
from app.main import app
from app.core.config import ROOT
from app.core.ffmpeg import tools
from app.models.schemas import RenderRequest
from app.renderer import encode, jobs

OUT = ROOT / "temp" / "export-quality"


def checked(args: list[str]) -> None:
    result = tools.run(args, timeout=600)
    assert result.returncode == 0, result.stderr


def frame(media: Path, destination: Path) -> None:
    checked(["-i", str(media), "-vf", "scale=in_color_matrix=bt709:in_range=tv:out_range=full,format=rgb24",
             "-frames:v", "1", "-y", str(destination)])


def compare(reference: Path, candidate: Path, mask: np.ndarray) -> dict:
    a = np.asarray(Image.open(reference).convert("RGB"), dtype=np.float64)
    b = np.asarray(Image.open(candidate).convert("RGB"), dtype=np.float64)
    delta = (a - b)[mask]
    mse = float(np.mean(delta ** 2))
    return {"rmse": float(np.sqrt(mse)), "psnr_db": float(10 * np.log10(255 ** 2 / max(1e-12, mse))),
            "mean_abs_error": float(np.abs(delta).mean()), "p99_abs_error": float(np.percentile(np.abs(delta), 99))}


def audit(name: str, values: dict) -> dict:
    dest = OUT / name
    dest.mkdir(parents=True, exist_ok=True)
    request = RenderRequest(**{"surah": 89, "fromAyah": 7, "toAyah": 7, **values})
    (dest / "request.json").write_text(request.model_dump_json(indent=2), encoding="utf-8")
    original = jobs.run_encode
    pipeline = {}

    def capture(bg_filter, bg_args, audio_path, persistent_png, segments, total, out_path,
                on_progress, register_proc, **kwargs):
        args = encode.build_args(bg_filter, bg_args, audio_path, persistent_png, segments, total,
                                 out_path, quality=kwargs.get("quality", "high"),
                                 overlay_scale=kwargs.get("overlay_scale"), fade=kwargs.get("fade", .28))
        (dest / "ffmpeg-args.json").write_text(json.dumps(args, indent=2), encoding="utf-8")
        background = Path(bg_args[bg_args.index("-i") + 1])
        stream = next(s for s in tools.probe_json(background)["streams"] if s["codec_type"] == "video")
        pipeline.update(background={k: stream.get(k) for k in (
            "codec_name", "width", "height", "pix_fmt", "sample_aspect_ratio")},
            overlay_dimensions=Image.open(segments[0].card_path).size,
            overlay_downscale=kwargs.get("overlay_scale"))
        for source in [persistent_png, segments[0].card_path]:
            shutil.copy2(source, dest / source.name)
        inputs = args[:args.index("-filter_complex")]
        graph = args[args.index("-filter_complex") + 1].split(";")
        graph[-1] = "[1:a]anullsink"
        final_label = graph[-2].split("]", 1)[0] + "]"
        rgb_graph = graph.copy()
        rgb_graph[-2] = final_label + "format=rgb24[vout]"
        checked([*inputs, "-filter_complex", ";".join(rgb_graph), "-map", "[vout]", "-frames:v", "1", str(dest / "pre-yuv.png")])
        graph[-2] = graph[-2].replace("[vout]", "[yuv]") + ";[yuv]scale=in_color_matrix=bt709:in_range=tv:out_range=full,format=rgb24[vout]"
        checked([*inputs, "-filter_complex", ";".join(graph), "-map", "[vout]", "-frames:v", "1", str(dest / "pre-encode.png")])
        original(bg_filter, bg_args, audio_path, persistent_png, segments, total, out_path,
                 on_progress, register_proc, **kwargs)

    with TestClient(app) as client, patch.object(jobs, "run_encode", capture):
        response = client.post("/api/render", json=request.model_dump())
        response.raise_for_status()
        job_id = response.json()["jobId"]
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            snapshot = client.get(f"/api/render/{job_id}").json()
            if snapshot["state"] in ("succeeded", "failed", "canceled"):
                break
            time.sleep(.5)
        assert snapshot["state"] == "succeeded", snapshot
    result = snapshot["result"]
    media = ROOT / result["path"]
    frame(media, dest / "decoded.png")
    checked(["-ss", "1", "-i", str(media), "-frames:v", "1", "-y", str(dest / "decoded-1s.png")])
    probe = tools.probe_json(media)
    dims = Image.open(dest / "decoded.png").size
    mask_image = Image.open(dest / "card_000.png").getchannel("A").resize(dims).filter(ImageFilter.MaxFilter(5))
    mask = np.asarray(mask_image) > 8
    report = {"result": result, "streams": probe["streams"], "pipeline": pipeline,
              "text_rgb_to_yuv": compare(dest / "pre-yuv.png", dest / "pre-encode.png", mask),
              "text_h264_only": compare(dest / "pre-encode.png", dest / "decoded.png", mask),
              "text_total": compare(dest / "pre-yuv.png", dest / "decoded.png", mask)}
    (dest / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"case": name, **{k: v for k, v in report.items() if k.startswith("text_")}, "file": str(media)}), flush=True)
    return report


if __name__ == "__main__":
    audit("still-high", {"background": {"id": "stock-pexels-210186"}})
    audit("still-max", {"background": {"id": "stock-pexels-210186"}, "quality": "max"})
    audit("motion-high", {"background": {"id": "ocean"}})
    audit("timeline-high", {"background": {"clips": [
        {"id": "a", "sourceId": "ocean", "trimStart": 1, "trimEnd": 3},
        {"id": "b", "sourceId": "dawn", "trimStart": 2, "trimEnd": 4}], "crossfade": True}})
    audit("uhd-high", {"resolution": "uhd", "background": {"id": "stock-pexels-210186"}})
    audit("light-high", {"resolution": "light", "background": {"id": "stock-pexels-210186"}})
