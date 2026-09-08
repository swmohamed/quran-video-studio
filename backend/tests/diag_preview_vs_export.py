"""Three-way quality diagnosis: browser preview vs pre-encode PNG vs MP4 frame."""
from __future__ import annotations

import asyncio
import base64
import http.server
import json
import shutil
import socketserver
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, ".")

from PIL import Image, ImageChops, ImageFilter, ImageStat

from app.core.config import FONTS_DIR, ROOT
from app.core.ffmpeg import tools
from app.models.schemas import BackgroundSettings, TextSettings
from app.renderer import background as rbg
from app.renderer import text as rtext
from app.renderer.encode import QUALITY_TIERS, build_args
from app.renderer.timeline import Segment
from app.services.quran import get_ayat, get_surah, get_translation

OUT = ROOT / "temp" / "preview_vs_export"
OUT.mkdir(parents=True, exist_ok=True)
SURAH, AYAH = 84, 1
W, H = 1080, 1920
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")


def sharpness(im: Image.Image) -> float:
    g = im.convert("L").filter(ImageFilter.FIND_EDGES)
    return float(ImageStat.Stat(g).var[0])


def crop_ayah(im: Image.Image) -> Image.Image:
    return im.crop((70, 720, 1010, 1480))


def compose_lossless(bg_path: Path, persist: Path, overlay: Path, dest: Path, ss: int) -> None:
    bg_filter = rbg.background_filter(BackgroundSettings(), W, H)
    scale = (
        f"format=rgba,scale={W}:{H}:flags=lanczos+accurate_rnd+full_chroma_int"
        if ss > 1
        else "format=rgba"
    )
    fc = ";".join(
        [
            bg_filter,
            f"[2:v]{scale}[persist]",
            "[bgv][persist]overlay=x=0:y=0:shortest=0:format=gbrp:alpha=straight[base]",
            f"[3:v]{scale}[ov0]",
            "[base][ov0]overlay=x=0:y=0:eof_action=pass:shortest=0:format=gbrp:alpha=straight[v0]",
            "[v0]format=rgba[vout]",
        ]
    )
    proc = tools.run(
        [
            "-y",
            *rbg.background_input_args(bg_path, 1.0),
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
            "-loop", "1", "-framerate", "30", "-t", "0.1", "-i", str(persist),
            "-loop", "1", "-framerate", "30", "-t", "0.1", "-i", str(overlay),
            "-filter_complex", fc,
            "-map", "[vout]",
            "-frames:v", "1",
            "-c:v", "png",
            str(dest),
        ],
        timeout=60,
    )
    if proc.returncode != 0 or not dest.exists():
        raise RuntimeError((proc.stderr or "")[-800:] or "compose failed")


def encode_and_extract(bg_path: Path, persist: Path, overlay: Path, mp4: Path, frame: Path, ss: int) -> None:
    dummy_audio = OUT / "silent.wav"
    tools.run(
        ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", "1.0", "-y", str(dummy_audio)],
        timeout=20,
    )
    seg = Segment(
        surah=SURAH, ayah=AYAH, audio_path=dummy_audio,
        duration=1.0, start=0.0, end=1.0, card_path=overlay,
    )
    args = build_args(
        rbg.background_filter(BackgroundSettings(), W, H),
        rbg.background_input_args(bg_path, 1.0),
        dummy_audio,
        persist,
        [seg],
        1.0,
        mp4,
        quality="high",
        overlay_scale=(W, H) if ss > 1 else None,
    )
    if "-progress" in args:
        i = args.index("-progress")
        del args[i : i + 2]
    if "-nostats" in args:
        args.remove("-nostats")
    proc = tools.run(args, timeout=90)
    if proc.returncode != 0 or not mp4.exists():
        raise RuntimeError((proc.stderr or "")[-800:])
    ext = tools.run(
        [
            "-y", "-ss", "0.05", "-i", str(mp4),
            "-vf", "scale=in_color_matrix=bt709:out_color_matrix=bt709:in_range=tv:out_range=full,format=rgb24",
            "-frames:v", "1", str(frame),
        ],
        timeout=20,
    )
    if ext.returncode != 0 or not frame.exists():
        raise RuntimeError((ext.stderr or "")[-400:])


def render_layers(ss: int) -> tuple[Path, Path]:
    ayat = get_ayat(SURAH, AYAH, AYAH)
    ts = TextSettings(outline=False)
    ov_w, ov_h = W * ss, H * ss
    scale = rtext.composition_scale(W, H) * ss
    code = get_translation("en-sahih").get("languageCode")

    def translation_for(a):
        return a["translations"].get(code) if code else None

    layout = rtext.compute_layout(SURAH, ayat, translation_for, ts, ov_w, ov_h, scale)
    persist = OUT / f"persist_ss{ss}.png"
    overlay = OUT / f"overlay_ss{ss}.png"
    rtext.render_persistent_frame(SURAH, ts, layout, ov_w, ov_h, scale).save(persist, format="PNG")
    rtext.render_ayah_overlay(
        ayat[0], translation_for(ayat[0]), ts, layout, ov_w, ov_h, scale
    ).save(overlay, format="PNG")
    print(f"  ss={ss} persist {Image.open(persist).size} overlay {Image.open(overlay).size} ar_size={layout.ar_size:.2f}")
    return persist, overlay


def _root_url(path: Path) -> str:
    return "/" + path.resolve().relative_to(ROOT).as_posix()


def freeze_bg_still(src: Path) -> Path:
    dest = OUT / "bg_still.png"
    if dest.exists() and dest.stat().st_size > 1000:
        return dest
    proc = tools.run(["-y", "-i", str(src), "-frames:v", "1", str(dest)], timeout=30)
    if proc.returncode != 0 or not dest.exists():
        raise RuntimeError((proc.stderr or "")[-400:] or "bg still failed")
    return dest


def write_preview_html(ayat, bg_still: Path) -> Path:
    a = ayat[0]
    meta = get_surah(SURAH)
    code = get_translation("en-sahih").get("languageCode")
    english = a["translations"].get(code) if code else ""
    marker = a.get("qpcMarker") or {}
    qpc_font = ""
    marker_html = ""
    if marker.get("page") and marker.get("char"):
        fp = FONTS_DIR / "qpc-v2" / f"p{int(marker['page'])}.ttf"
        if fp.exists():
            qpc_font = (
                f"@font-face {{ font-family: 'p{marker['page']}-v2'; "
                f"src: url('{_root_url(fp)}') format('truetype'); }}"
            )
            marker_html = (
                f"<span class='qvs-ayah-marker qvs-ayah-marker-qpc' dir='rtl' lang='ar' "
                f"style=\"font-family:'p{marker['page']}-v2'\">{marker['char']}</span>"
            )
    last = a["arabic"].rstrip()
    sp = last.rfind(" ")
    if sp >= 0:
        verse = f"{last[: sp + 1]}<span class='qvs-last-word'>{last[sp + 1 :]}{marker_html}</span>"
    else:
        verse = f"{last}{marker_html}"
    amiri = _root_url(FONTS_DIR / "Amiri-Regular.ttf")
    amiri_b = _root_url(FONTS_DIR / "Amiri-Bold.ttf")
    inter = _root_url(FONTS_DIR / "Inter.ttf")
    bg = _root_url(bg_still)
    html = f"""<!doctype html>
<html><head><meta charset="utf-8">
<style>
@font-face {{ font-family: Amiri; src: url('{amiri}') format('truetype'); font-weight: 400; }}
@font-face {{ font-family: Amiri; src: url('{amiri_b}') format('truetype'); font-weight: 700; }}
@font-face {{ font-family: Inter; src: url('{inter}') format('truetype'); font-weight: 500; }}
{qpc_font}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
html, body {{
  width: {W}px; height: {H}px; overflow: hidden; background: #000;
  -webkit-font-smoothing: antialiased;
  text-rendering: optimizeLegibility;
}}
.stage {{ position: relative; width: {W}px; height: {H}px; overflow: hidden; background: #0c0d11; }}
.bg {{ position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; object-position: center 50%;
      filter: brightness(0.8) contrast(1) saturate(0.9); }}
.dim {{ position: absolute; inset: 0; background: rgba(0,0,0,0.42); }}
.header {{ position: absolute; inset-inline: 0; top: {max(24, round(H * 0.07))}px; display: flex; flex-direction: column; align-items: center; gap: 18px; }}
.card {{ position: absolute; left: 50%; top: 52%; transform: translate(-50%,-50%); width: {round(W * 0.92)}px;
        background: rgba(10,12,18,0.70); border-radius: 24px; padding: 32px; display: flex; flex-direction: column; align-items: center; justify-content: center; }}
.ar {{ font-family: Amiri, serif; font-size: 68px; line-height: 1.85; color: #f5f1e8; text-align: center; padding-inline: 4px; }}
.tr {{ font-family: Amiri, serif; font-size: 40px; line-height: 1.5; color: #d8d2c4; text-align: center; margin-top: 32px; padding-inline: 4px; }}
.qvs-ayah-marker {{ display: inline; margin-inline-start: 0.12em; font-size: 1.12em; line-height: 1; unicode-bidi: isolate; }}
.qvs-ayah-marker-qpc {{ font-size: 1.42em; }}
.qvs-last-word {{ white-space: nowrap; }}
</style></head>
<body>
<div class="stage">
  <img class="bg" src="{bg}" alt="">
  <div class="dim"></div>
  <div class="header">
    <div lang="ar" dir="rtl" style="font-family:Amiri;font-weight:700;font-size:64px;line-height:1.2;color:#f5f1e8">{meta['arabicName']}</div>
    <div style="font-family:Inter;font-size:30px;line-height:1.2;letter-spacing:0.08em;color:#f5f1e8;font-weight:500">{meta['englishName'].upper()}</div>
  </div>
  <div class="card">
    <div lang="ar" dir="rtl" class="ar">{verse}</div>
    <div dir="ltr" class="tr">{english}</div>
  </div>
</div>
</body></html>"""
    path = OUT / "preview.html"
    path.write_text(html, encoding="utf-8")
    return path


def _start_root_server():
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(ROOT), **kwargs)

        def log_message(self, *_args):
            return

    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def _wait_cdp(port: int, tries: int = 40) -> dict:
    url = f"http://127.0.0.1:{port}/json/version"
    last = ""
    for _ in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                return json.loads(r.read().decode())
        except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as exc:
            last = str(exc)
            time.sleep(0.15)
    raise RuntimeError(f"cdp not ready: {last}")


async def _cdp_capture(ws_url: str, page_url: str, dest: Path) -> None:
    import websockets

    async with websockets.connect(ws_url, max_size=25_000_000) as ws:
        nid = 0

        async def call(method: str, params: dict | None = None) -> dict:
            nonlocal nid
            nid += 1
            await ws.send(json.dumps({"id": nid, "method": method, "params": params or {}}))
            while True:
                msg = json.loads(await ws.recv())
                if msg.get("id") == nid:
                    if "error" in msg:
                        raise RuntimeError(msg["error"])
                    return msg.get("result") or {}

        await call("Page.enable")
        await call(
            "Emulation.setDeviceMetricsOverride",
            {"width": W, "height": H, "deviceScaleFactor": 1, "mobile": False},
        )
        await call("Page.navigate", {"url": page_url})
        end = time.time() + 12
        while time.time() < end:
            try:
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=1))
            except TimeoutError:
                continue
            if msg.get("method") == "Page.loadEventFired":
                break
        try:
            await call("Runtime.evaluate", {"expression": "document.fonts.ready", "awaitPromise": True})
        except Exception:
            pass
        await asyncio.sleep(0.25)
        result = await call(
            "Page.captureScreenshot",
            {"format": "png", "fromSurface": True, "captureBeyondViewport": True},
        )
        dest.write_bytes(base64.b64decode(result["data"]))


def chrome_screenshot(html: Path, dest: Path) -> None:
    if not CHROME.exists():
        raise RuntimeError("Chrome not found")
    dest = dest.resolve()
    if dest.exists():
        dest.unlink()
    profile = OUT / "cdp-profile"
    if profile.exists():
        shutil.rmtree(profile, ignore_errors=True)
    profile.mkdir(parents=True, exist_ok=True)
    httpd = _start_root_server()
    http_port = httpd.server_address[1]
    rel = html.resolve().relative_to(ROOT).as_posix()
    page_url = f"http://127.0.0.1:{http_port}/{rel}"
    dbg_port = 9335
    proc = subprocess.Popen(
        [
            str(CHROME),
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--no-first-run",
            "--no-default-browser-check",
            "--force-device-scale-factor=1",
            f"--window-size={W},{H}",
            f"--remote-debugging-port={dbg_port}",
            f"--user-data-dir={profile}",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        info = _wait_cdp(dbg_port)
        tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{dbg_port}/json/list", timeout=3).read())
        page = next((t for t in tabs if t.get("type") == "page" and t.get("webSocketDebuggerUrl")), None)
        ws_url = (page or info).get("webSocketDebuggerUrl")
        if not ws_url:
            raise RuntimeError("no cdp websocket")
        asyncio.run(_cdp_capture(ws_url, page_url, dest))
        if not dest.exists() or dest.stat().st_size < 1000:
            raise RuntimeError("cdp screenshot empty")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        httpd.shutdown()


def _rms(a: Image.Image, b: Image.Image) -> float:
    d = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
    st = ImageStat.Stat(d)
    return round((sum(st.var) / max(len(st.var), 1)) ** 0.5, 2)


def _zoom(im: Image.Image, dest: Path) -> None:
    sl = crop_ayah(im).crop((200, 70, 740, 230))
    sl.resize((sl.width * 4, sl.height * 4), Image.Resampling.NEAREST).save(dest)


def main() -> None:
    print("== three-way preview vs export ==")
    ayat = get_ayat(SURAH, AYAH, AYAH)
    bg_path = rbg.resolve("night-sky")
    bg_still = freeze_bg_still(bg_path)
    ss_current = rtext.text_supersample("fhd", 68)
    print("current supersample", ss_current, "outline", TextSettings().outline, "tiers", QUALITY_TIERS)

    persist_ss, overlay_ss = render_layers(ss_current)
    persist_1, overlay_1 = render_layers(1)

    pre_ss = OUT / "preencode_ss.png"
    pre_1 = OUT / "preencode_native.png"
    print("composing lossless pre-encode frames...")
    compose_lossless(bg_path, persist_ss, overlay_ss, pre_ss, ss_current)
    compose_lossless(bg_path, persist_1, overlay_1, pre_1, 1)

    mp4 = OUT / "diag.mp4"
    post = OUT / "postencode.png"
    print("encoding 1s MP4 with current pipeline...")
    encode_and_extract(bg_path, persist_ss, overlay_ss, mp4, post, ss_current)

    html = write_preview_html(ayat, bg_still)
    preview = OUT / "preview_native.png"
    print("capturing Chrome 1080x1920 preview...")
    chrome_screenshot(html, preview)

    files = {
        "preview": preview,
        "preencode_ss": pre_ss,
        "preencode_native": pre_1,
        "postencode": post,
    }
    report = {}
    opened = {}
    for name, p in files.items():
        im = Image.open(p).convert("RGB")
        opened[name] = im
        im.save(OUT / f"{name}_full.png")
        crop_ayah(im).save(OUT / f"{name}_card.png")
        _zoom(im, OUT / f"zoom_{name}.png")
        report[name] = {"size": list(im.size), "card_sharpness": round(sharpness(crop_ayah(im)), 2)}
        print(f"  {name:18} {im.size} sharpness={report[name]['card_sharpness']}")

    report["rms_preview_vs_pre"] = _rms(crop_ayah(opened["preview"]), crop_ayah(opened["preencode_native"]))
    report["rms_pre_vs_post"] = _rms(crop_ayah(opened["preencode_native"]), crop_ayah(opened["postencode"]))
    report["rms_preview_vs_post"] = _rms(crop_ayah(opened["preview"]), crop_ayah(opened["postencode"]))
    print("  rms preview vs pre ", report["rms_preview_vs_pre"])
    print("  rms pre vs post    ", report["rms_pre_vs_post"])
    print("  rms preview vs post", report["rms_preview_vs_post"])

    ov = Image.open(overlay_1).convert("RGBA")
    bbox = ov.getbbox()
    if bbox:
        ink = ov.crop(bbox)
        ink.save(OUT / "overlay_ink.png")
        alpha = list(ink.getchannel("A").getdata())
        rgb = list(ink.convert("RGB").getdata())
        solid = {p for p, al in zip(rgb, alpha) if al > 220}
        mid = [p for p, al in zip(rgb, alpha) if 40 <= al <= 180]
        mid_mean = (
            [round(sum(c[i] for c in mid) / len(mid), 1) for i in range(3)] if mid else None
        )
        report["overlay_bbox"] = list(bbox)
        report["ink_solid_unique"] = len(solid)
        report["ink_solid_sample"] = [list(p) for p in list(solid)[:6]]
        report["ink_mid_mean_rgb"] = mid_mean
        report["ink_mid_n"] = len(mid)
        print("  overlay bbox", bbox, "solid unique", len(solid), "mid mean", mid_mean)

        import numpy as np

        def _shift(ref: Image.Image, other: Image.Image) -> tuple[int, int]:
            A = np.asarray(ref.convert("L"), dtype=np.float32)
            B = np.asarray(other.convert("L"), dtype=np.float32)
            R = np.fft.fft2(A) * np.conj(np.fft.fft2(B))
            R /= np.abs(R) + 1e-9
            corr = np.fft.ifft2(R).real
            y, x = np.unravel_index(int(np.argmax(corr)), corr.shape)
            if y > A.shape[0] // 2:
                y -= A.shape[0]
            if x > A.shape[1] // 2:
                x -= A.shape[1]
            return int(x), int(y)

        band = (80, 860, 1000, 1140)
        pv = opened["preview"].crop(band)
        pr = opened["preencode_native"].crop(band)
        po = opened["postencode"].crop(band)
        dx, dy = _shift(pv, pr)
        report["align_pre_dx_dy"] = [dx, dy]
        print("  phase shift pre vs preview", dx, dy)
        w, h = pv.size
        x0, y0 = max(0, dx), max(0, dy)
        x1, y1 = min(w, w + dx), min(h, h + dy)
        if x1 > x0 + 8 and y1 > y0 + 8:
            a = pv.crop((x0, y0, x1, y1))
            b = pr.crop((x0 - dx, y0 - dy, x1 - dx, y1 - dy))
            c = po.crop((x0 - dx, y0 - dy, x1 - dx, y1 - dy))
            a.save(OUT / "band_preview.png")
            b.save(OUT / "band_pre.png")
            c.save(OUT / "band_post.png")
            report["aligned_band_sharp"] = {
                "preview": round(sharpness(a), 2),
                "pre": round(sharpness(b), 2),
                "post": round(sharpness(c), 2),
            }
            report["rms_aligned_preview_vs_pre"] = _rms(a, b)
            report["rms_aligned_pre_vs_post"] = _rms(b, c)
            print("  aligned sharpness", report["aligned_band_sharp"])
            print("  aligned rms preview vs pre", report["rms_aligned_preview_vs_pre"])
            print("  aligned rms pre vs post", report["rms_aligned_pre_vs_post"])

    (OUT / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    probe = tools.probe_json(mp4)
    v = next(s for s in probe["streams"] if s.get("codec_type") == "video")
    print("mp4", v.get("width"), v.get("height"), v.get("codec_name"), v.get("pix_fmt"), v.get("profile"))
    print("files in", OUT)


if __name__ == "__main__":
    main()
