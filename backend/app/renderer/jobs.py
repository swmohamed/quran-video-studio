"""Render job orchestration: staged pipeline with real progress, cancel, verification."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.config import (
    FADE_SECONDS,
    MAX_AYAHS_PER_RENDER,
    OUTPUT_DIR,
    ROOT,
    TEMP_DIR,
    platform_dims,
    rel_to_root,
)
from app.core.ffmpeg import tools
from app.models.schemas import RenderRequest
from app.renderer import audio as raudio
from app.renderer import background as rbg
from app.renderer import bg_timeline as bgtl
from app.renderer import phrases
from app.renderer import text as rtext
from app.renderer.encode import EncodeError, run_encode, run_prores_encode
from app.renderer.timeline import Segment, total_duration
from app.services import reciters as recsvc
from app.services import surah_audio
from app.services.quran import get_ayat, get_surah, get_translation


class JobError(RuntimeError):
    pass


@dataclass
class Job:
    id: str
    request: RenderRequest
    state: str = "queued"  # queued|running|succeeded|failed|canceled
    stage: str = "Queued"
    progress: float = 0.0
    detail: str = ""
    error: str | None = None
    created_at: float = field(default_factory=time.time)
    result: dict[str, Any] | None = None
    proc: subprocess.Popen | None = None
    cancel_requested: bool = False
    started_at: float | None = None
    finished_at: float | None = None
    diagnostics: list[str] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def snapshot(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "state": self.state,
            "stage": self.stage,
            "progress": round(self.progress, 4),
            "detail": self.detail,
            "error": self.error,
            "result": self.result,
            "queuePosition": _queue_position(self),
            "createdAt": self.created_at,
            "startedAt": self.started_at,
            "finishedAt": self.finished_at,
            "diagnostics": list(self.diagnostics),
        }


_jobs: dict[str, Job] = {}
_jobs_lock = threading.Lock()
_render_slot = threading.Semaphore(1)
MAX_JOB_HISTORY = 100
JOB_TTL_SECONDS = 24 * 60 * 60


def _prune_jobs() -> None:
    """Caller must hold _jobs_lock."""
    now = time.time()
    terminal = [j for j in _jobs.values() if j.state in ("succeeded", "failed", "canceled")]
    expired = {j.id for j in terminal if now - (j.finished_at or j.created_at) > JOB_TTL_SECONDS}
    excess = sorted((j for j in terminal if j.id not in expired), key=lambda j: j.finished_at or j.created_at)[:-MAX_JOB_HISTORY]
    for jid in expired | {j.id for j in excess}:
        _jobs.pop(jid, None)


def _queue_position(job: Job) -> int | None:
    if job.state != "queued":
        return None
    with _jobs_lock:
        queued = sorted((j for j in _jobs.values() if j.state == "queued"), key=lambda j: j.created_at)
    return next((i + 1 for i, item in enumerate(queued) if item.id == job.id), None)

STAGE_WEIGHTS = [
    ("prepare", 0.04),
    ("audio", 0.14),
    ("timeline", 0.02),
    ("cards", 0.15),
    ("encode", 0.57),
    ("verify", 0.08),
]


def create_job(req: RenderRequest) -> Job:
    job = Job(id=uuid.uuid4().hex[:12], request=req)
    with _jobs_lock:
        _prune_jobs()
        _jobs[job.id] = job
    threading.Thread(target=_run, args=(job,), daemon=True).start()
    return job


def get_job(job_id: str) -> Job | None:
    with _jobs_lock:
        _prune_jobs()
        return _jobs.get(job_id)


def cancel_job(job_id: str) -> bool:
    job = get_job(job_id)
    if not job or job.state not in ("queued", "running"):
        return False
    job.cancel_requested = True
    proc = job.proc
    if proc and proc.poll() is None:
        try:
            proc.kill()
        except OSError:
            pass
    job.state = "canceled"
    job.stage = "Canceled"
    job.finished_at = time.time()
    return True


def _stage_progress(job: Job, stage_key: str) -> float:
    done = 0.0
    for key, w in STAGE_WEIGHTS:
        if key == stage_key:
            return done
        done += w
    return done


def _update(job: Job, stage_key: str, label: str, frac: float, detail: str = "") -> None:
    _check_cancel(job)
    base = _stage_progress(job, stage_key)
    weight = dict(STAGE_WEIGHTS)[stage_key]
    job.stage = label
    job.detail = detail
    # Optional deliverables share the encode budget. Never display a completed
    # main encode as 99% and then jump back to 35% for the Light copy/master.
    copies = 1 + int(job.request.withLight and job.request.resolution != "light") + int(job.request.archivalMaster)
    if stage_key == "encode":
        copy_index = 0
        if label == "Encoding Light copy":
            copy_index = 1
        elif label == "Encoding archival master":
            copy_index = copies - 1
        frac = (copy_index + max(0.0, min(1.0, frac))) / copies
    if stage_key == "verify" and copies > 1:
        # Primary verification runs before optional encodes; reserve the final
        # verification progress for after every requested file is finished.
        base, weight, frac = _stage_progress(job, "encode"), dict(STAGE_WEIGHTS)["encode"], 1 / copies
    job.progress = min(0.999, max(job.progress, base + weight * max(0.0, min(1.0, frac))))


def _check_cancel(job: Job) -> None:
    if job.cancel_requested:
        raise JobError("Render canceled")


def _slug(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s or "video"


def _save_rgba_png(img: Any, path: Path) -> None:
    """Lossless RGBA PNG — never JPEG, never a flattened RGB copy."""
    if getattr(img, "mode", "RGBA") != "RGBA":
        img = img.convert("RGBA")
    img.save(path, format="PNG", compress_level=1)


def _ratio(value: Any) -> float:
    try:
        left, right = str(value).split("/", 1)
        return float(left) / float(right) if float(right) else 0.0
    except (TypeError, ValueError):
        return 0.0


def _verify_output(path: Path, width: int, height: int, total: float) -> tuple[dict, dict, float, list[str]]:
    info = tools.probe_json(path)
    streams = info.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if v is None or a is None:
        raise JobError("Rendered file is missing a video or audio stream.")
    checks = [
        (v.get("codec_name") == "h264", f"Unexpected video codec: {v.get('codec_name')}"),
        (v.get("pix_fmt") == "yuv420p", f"Unexpected pixel format: {v.get('pix_fmt')}"),
        (v.get("sample_aspect_ratio") == "1:1", "Video must use square pixels."),
        (v.get("color_range") == "tv", "Video must declare limited-range delivery color."),
        (int(v.get("width", 0)) == width and int(v.get("height", 0)) == height,
         f"Unexpected resolution: {v.get('width')}x{v.get('height')}"),
        (abs(_ratio(v.get("avg_frame_rate")) - 30.0) < 0.05, f"Unexpected frame rate: {v.get('avg_frame_rate')}"),
        (v.get("color_space") == "bt709" and v.get("color_transfer") == "bt709" and v.get("color_primaries") == "bt709",
         "Video is missing required BT.709 color tags."),
        (a.get("codec_name") == "aac", f"Unexpected audio codec: {a.get('codec_name')}"),
        (int(a.get("sample_rate", 0)) == 44100, f"Unexpected audio sample rate: {a.get('sample_rate')}"),
        (int(a.get("channels", 0)) == 2, f"Unexpected audio channels: {a.get('channels')}"),
        (abs(float(v.get("start_time", 0) or 0)) <= 0.08, f"Video start time is {v.get('start_time')}"),
        (abs(float(a.get("start_time", 0) or 0)) <= 0.08, f"Audio start time is {a.get('start_time')}"),
    ]
    for ok, message in checks:
        if not ok:
            raise JobError(message)
    final_dur = float(info["format"]["duration"])
    if abs(final_dur - total) > 0.75:
        raise JobError(f"Duration mismatch: video {final_dur:.2f}s vs expected {total:.2f}s")
    warnings: list[str] = []
    if v.get("nb_frames") not in (None, "N/A"):
        expected_frames = round(total * 30)
        if abs(int(v["nb_frames"]) - expected_frames) > 2:
            raise JobError(f"Unexpected frame count: {v['nb_frames']} vs {expected_frames}")
    else:
        warnings.append("ffprobe did not expose a video frame count.")
    return v, a, final_dur, warnings


def _output_geometry(platform: str, resolution: str) -> tuple[int, int, float]:
    """Output size plus the scale for effects authored on the base canvas."""
    base_w, base_h = platform_dims(platform)
    if resolution == "uhd":
        return base_w * 2, base_h * 2, 2.0
    if resolution == "light":
        return base_w // 2, base_h // 2, 0.5
    return base_w, base_h, 1.0


def phrase_segments(segments: list[Segment], ayat: list[dict], timings: list[dict],
                    offset: float) -> tuple[list[Segment], int]:
    """Segments split into short phrases where the ayah has usable word timestamps.

    offset = where the video's zero sits in the recording (s). Returns the segments and how
    many ayat were split or could have been (a short ayah is one phrase already).
    """
    words = {t["ayah"]: t.get("words") for t in timings}
    text = {a["ayah"]: a["arabic"] for a in ayat}
    out: list[Segment] = []
    done = 0
    for seg in segments:
        parts = phrases.timed(text[seg.ayah], words.get(seg.ayah), seg.start, seg.end, offset)
        if parts is None:
            if len(phrases.split(text[seg.ayah])) == 1:
                done += 1
            out.append(seg)
            continue
        done += 1
        last_word = max(p.last for p, _, _ in parts)
        out.extend(
            Segment(surah=seg.surah, ayah=seg.ayah, audio_path=seg.audio_path, duration=b - a,
                    start=a, end=b, text=p.text, ends_ayah=p.last == last_word)
            for p, a, b in parts
        )
    return out, done


def _run(job: Job) -> None:
    req = job.request
    tmp = TEMP_DIR / job.id
    output_paths: list[Path] = []
    slot_acquired = False
    try:
        while not _render_slot.acquire(timeout=0.25):
            _check_cancel(job)
        slot_acquired = True
        _check_cancel(job)
        tmp.mkdir(parents=True, exist_ok=True)
        job.state = "running"
        job.started_at = time.time()
        _update(job, "prepare", "Preparing", 0.3, "Validating request")

        count = req.toAyah - req.fromAyah + 1
        if count > MAX_AYAHS_PER_RENDER:
            raise JobError(f"Selection is {count} ayahs; the maximum per render is {MAX_AYAHS_PER_RENDER}.")
        ayat = get_ayat(req.surah, req.fromAyah, req.toAyah)
        recsvc.get_reciter(req.reciter)
        translation_meta = get_translation(req.translation)
        bgtl.resolve_clips(req.background)
        out_w, out_h, blur_scale = _output_geometry(req.platform, req.resolution)
        ty_scale = rtext.composition_scale(out_w, out_h)
        # FHD matches Preview at native 1080×1920. LIGHT still supersamples.
        ss = rtext.text_supersample(req.resolution, req.text.arabic.size)
        ov_w, ov_h = out_w * ss, out_h * ss
        ov_scale = ty_scale * ss

        _update(job, "prepare", "Preparing", 1.0, f"{len(ayat)} ayahs, reciter {req.reciter}")

        # --- audio: prefer ONE continuous full-surah recording + exact timestamps ---
        audio_paths: list[Path] = []
        combined_wav: Path | None = None
        audio_mode = "verses"
        rec = recsvc.get_reciter(req.reciter)
        provider_cfg = surah_audio.reciter_provider(rec)
        if provider_cfg:
            try:
                _update(job, "audio", "Preparing continuous recitation", 0.2,
                        "Using full-surah recording with official timestamps")
                surah_file, info = surah_audio.ensure_surah(
                    req.reciter, provider_cfg, req.surah, rec, need_words=req.phraseText)
                file_dur = tools.probe_duration(surah_file)
                start_s, end_s, bounds = surah_audio.range_bounds(
                    req.fromAyah, req.toAyah, get_surah(req.surah)["ayahCount"], info, file_dur,
                    use_word=rec.get("surahBoundary") == "word",
                )
                seg_wav = tmp / "segment.wav"
                proc = tools.run(
                    ["-i", str(surah_file), "-ss", f"{start_s:.3f}", "-to", f"{end_s:.3f}",
                     "-vn", "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", "-y", str(seg_wav)],
                    timeout=300,
                )
                if proc.returncode != 0 or not seg_wav.exists():
                    raise surah_audio.SurahAudioError("segment extraction failed")
                audio_total = tools.probe_duration(seg_wav)
                expected = end_s - start_s
                if abs(audio_total - expected) > 0.35:
                    raise surah_audio.SurahAudioError(
                        f"timestamp mismatch: extracted {audio_total:.2f}s vs expected {expected:.2f}s"
                    )
                combined_wav = seg_wav
                segments = []
                for i, (ayah, rel) in enumerate(bounds):
                    next_rel = bounds[i + 1][1] if i + 1 < len(bounds) else audio_total
                    segments.append(Segment(surah=req.surah, ayah=ayah, audio_path=seg_wav,
                                             duration=next_rel - rel, start=rel, end=next_rel))
                audio_mode = "surah"
                surah_start_s = start_s
                _update(job, "audio", "Preparing continuous recitation", 1.0,
                        f"One continuous segment {audio_total:.1f}s (no joins)")
            except Exception as exc:  # noqa: BLE001
                _update(job, "audio", "Preparing audio", 0.5,
                        f"Full-surah mode unavailable ({exc}); using verse-by-verse")

        if audio_mode == "verses":
            for i, a in enumerate(ayat):
                _update(job, "audio", "Fetching recitation audio", i / len(ayat),
                        f"Ayah {a['ayah']} of {req.toAyah}")
                audio_paths.append(recsvc.download_ayah(req.reciter, req.surah, a["ayah"]))

            _update(job, "audio", "Building continuous audio", 0.4,
                    "Decoding verses, preserving natural tails")
            combined_wav = tmp / "recitation.wav"
            spans, audio_total = raudio.build_continuous(audio_paths, combined_wav)
            _update(job, "audio", "Building continuous audio", 1.0,
                    f"{len(spans)} ayahs joined with zero gap ({audio_total:.1f}s)")

            segments = [
                Segment(surah=req.surah, ayah=a["ayah"], audio_path=combined_wav,
                        duration=sp.duration, start=sp.start, end=sp.end)
                for a, sp in zip(ayat, spans)
            ]
        lead_trimmed = 0.0
        if req.trimLeadSilence and combined_wav is not None and segments:
            lead = raudio.lead_silence(combined_wav)
            if lead > 0 and segments[0].end - lead > 0.5:
                trimmed = tmp / "recitation_trimmed.wav"
                raudio.trim_head(combined_wav, lead, trimmed)
                combined_wav = trimmed
                for i, s in enumerate(segments):
                    s.start = 0.0 if i == 0 else s.start - lead
                    s.end -= lead
                    s.duration = s.end - s.start
                    s.audio_path = trimmed
                if audio_mode == "surah":
                    surah_start_s += lead
                lead_trimmed = lead
                _update(job, "audio", "Preparing audio", 1.0,
                        f"Cut {lead:.2f}s of quiet before the first word")
        total = total_duration(segments)
        if total <= 0:
            raise JobError("Measured audio duration is zero; cannot render.")
        # --- optional: each ayah a few words at a time, from official word timestamps ---
        # `segments` stays one entry per ayah for reports; `shown` is what is on screen.
        shown = segments
        phrase_ayahs = 0
        if req.phraseText and audio_mode == "surah" and not translation_meta.get("languageCode"):
            shown, phrase_ayahs = phrase_segments(segments, ayat, info["timings"], surah_start_s)
        if req.phraseText and any(
            s.text is None and len(phrases.words_of(next(a["arabic"] for a in ayat if a["ayah"] == s.ayah)))
            > phrases.JOINED_MAX for s in shown
        ):
            # A long ayah that has to stay whole cannot use type sized for a few words.
            req.text.arabic.size = max(36, int(req.text.arabic.size * phrases.WHOLE_AYAH_SCALE))
        shown_ayat = [
            {**next(a for a in ayat if a["ayah"] == s.ayah),
             **({} if s.text is None else {"arabic": s.text, "endsAyah": s.ends_ayah})}
            for s in shown
        ]
        _update(job, "timeline", "Building timeline", 1.0,
                f"Total duration {total:.1f}s across {len(segments)} ayahs")

        # --- persistent composition + text-only ayah overlays ---
        def translation_for(a: dict) -> str | None:
            if not translation_meta.get("languageCode"):
                return None
            return a["translations"].get(translation_meta["languageCode"])

        _update(job, "cards", "Rendering composition", 0.1, "Laying out persistent frame")
        layout = rtext.compute_layout(req.surah, shown_ayat, translation_for, req.text, ov_w, ov_h, ov_scale,
                                      wide=req.phraseText)
        persistent_png = tmp / "persistent.png"
        _save_rgba_png(
            rtext.render_persistent_frame(req.surah, req.text, layout, ov_w, ov_h, ov_scale),
            persistent_png,
        )

        for i, seg in enumerate(shown):
            _check_cancel(job)
            _update(job, "cards", "Rendering verses", i / len(shown),
                    f"Typesetting ayah {seg.ayah} ({i + 1}/{len(shown)})")
            overlay = rtext.render_ayah_overlay(shown_ayat[i], translation_for(shown_ayat[i]), req.text, layout, ov_w, ov_h, ov_scale)
            card_path = tmp / f"card_{i:03d}.png"
            _save_rgba_png(overlay, card_path)
            seg.card_path = card_path
        _update(job, "cards", "Rendering verses", 1.0)

        # --- background + audio inputs (single continuous track) ---
        _update(job, "encode", "Encoding video", 0.0, "Starting FFmpeg")
        def register(proc: subprocess.Popen) -> None:
            job.proc = proc
            if job.cancel_requested:
                proc.kill()

        bg_args = bgtl.prepare_input_args(req.background, total, tmp, out_w, out_h, register_proc=register)
        _check_cancel(job)
        bg_filter = rbg.background_filter(
            req.background, out_w, out_h, blur_scale=blur_scale,
        )
        stamp = time.strftime("%Y%m%d-%H%M%S")
        surah_name = _slug(get_surah_name(req.surah))
        out_name = f"{surah_name}-{req.surah}-{req.fromAyah}-{req.toAyah}-{req.reciter}-{stamp}-{job.id}.mp4"
        out_path = OUTPUT_DIR / out_name
        output_paths.append(out_path)

        def on_encode_progress(frac: float) -> None:
            _update(job, "encode", "Encoding video", frac,
                    f"{int(frac * 100)}% \u00b7 {int(total * frac)}s of {int(total)}s")

        run_encode(
            bg_filter, bg_args, combined_wav, persistent_png, shown,
            total, out_path,
            on_encode_progress, register,
            quality=req.quality,
            overlay_scale=(out_w, out_h) if ss > 1 else None,
            fade=req.fadeMs / 1000.0,
            intro_fade=req.introFadeMs / 1000.0,
                intro_black=req.introBlackMs / 1000.0,
        )

        # --- verify ---
        _update(job, "verify", "Verifying output", 0.3, "ffprobe checks")
        v, a, final_dur, probe_warnings = _verify_output(out_path, out_w, out_h, total)
        _update(job, "verify", "Verifying output", 1.0, "All checks passed")

        # --- optional Light copy (540-class) for WhatsApp / small players ---
        light_result: dict = {}
        if req.withLight and req.resolution != "light":
            lw, lh, light_blur_scale = _output_geometry(req.platform, "light")
            lty = rtext.composition_scale(lw, lh)
            lss = rtext.text_supersample("light", req.text.arabic.size)
            lovw, lovh = lw * lss, lh * lss
            lovs = lty * lss
            _update(job, "encode", "Encoding Light copy", 0.0, "540-class version for WhatsApp & small players")
            llayout = rtext.compute_layout(req.surah, shown_ayat, translation_for, req.text, lovw, lovh, lovs,
                                           wide=req.phraseText)
            lpersist = tmp / "persistent_light.png"
            _save_rgba_png(
                rtext.render_persistent_frame(req.surah, req.text, llayout, lovw, lovh, lovs),
                lpersist,
            )
            lsegs = []
            for i, seg in enumerate(shown):
                _check_cancel(job)
                _update(job, "encode", "Encoding Light copy", 0.05 + 0.1 * i / len(shown),
                        f"Typesetting light copy ayah {seg.ayah}")
                lc = tmp / f"card_light_{i:03d}.png"
                _save_rgba_png(
                    rtext.render_ayah_overlay(
                        shown_ayat[i], translation_for(shown_ayat[i]), req.text, llayout, lovw, lovh, lovs,
                    ),
                    lc,
                )
                lsegs.append(Segment(surah=seg.surah, ayah=seg.ayah, audio_path=seg.audio_path,
                                     duration=seg.duration, start=seg.start, end=seg.end, card_path=lc))
            lout_name = out_name.replace(".mp4", "-light.mp4")
            lout_path = OUTPUT_DIR / lout_name
            output_paths.append(lout_path)
            lbg_filter = rbg.background_filter(
                req.background, lw, lh, blur_scale=light_blur_scale,
            )
            run_encode(
                lbg_filter, bg_args, combined_wav, lpersist, lsegs,
                total, lout_path,
                lambda f: _update(job, "encode", "Encoding Light copy", 0.1 + 0.9 * f,
                                  f"Light copy {int(f * 100)}%"),
                register,
                quality=req.quality,
                overlay_scale=(lw, lh),
                fade=req.fadeMs / 1000.0,
                intro_fade=req.introFadeMs / 1000.0,
                intro_black=req.introBlackMs / 1000.0,
            )
            _lv, _la, _ldur, light_probe_warnings = _verify_output(lout_path, lw, lh, total)
            probe_warnings.extend(f"Light copy: {warning}" for warning in light_probe_warnings)
            light_result = {
                "lightFilename": lout_name,
                "lightUrl": f"/static/output/{lout_name}",
                "lightSizeBytes": lout_path.stat().st_size,
                "lightResolution": f"{lw}x{lh}",
            }
            # --- single MP4 containing BOTH video tracks (normal + light) ---
            d_name = out_name.replace(".mp4", "-dual.mp4")
            d_path = OUTPUT_DIR / d_name
            output_paths.append(d_path)
            mux = tools.run(
                ["-i", str(out_path), "-i", str(lout_path),
                 "-map", "0:v:0", "-map", "0:a:0", "-map", "1:v:0",
                 "-c", "copy",
                 "-disposition:v:0", "default",
                 "-metadata:s:v:0", f"title=HD {out_w}x{out_h}",
                 "-metadata:s:v:1", f"title=Light {lw}x{lh}",
                 "-movflags", "+faststart", "-y", str(d_path)],
                timeout=300,
            )
            if mux.returncode != 0 or not d_path.exists():
                raise JobError("dual-track mux failed")
            light_result.update({
                "dualFilename": d_name,
                "dualUrl": f"/static/output/{d_name}",
                "dualSizeBytes": d_path.stat().st_size,
            })
            _update(job, "encode", "Encoding Light copy", 1.0)

        warnings, audio_metrics = raudio.quality_warnings(combined_wav)
        warnings = probe_warnings + warnings
        archival_result: dict[str, Any] = {}
        if req.archivalMaster:
            master_name = out_name.replace(".mp4", "-master.mov")
            master_path = OUTPUT_DIR / master_name
            output_paths.append(master_path)
            run_prores_encode(
                bg_filter, bg_args, combined_wav, persistent_png, shown, total, master_path,
                req.fadeMs / 1000.0, req.archivalProfile,
                overlay_scale=(out_w, out_h) if ss > 1 else None,
                register_proc=register,
                on_progress=lambda f: _update(job, "encode", "Encoding archival master", f,
                                              f"ProRes master {int(f * 100)}%"),
            )
            archival_result = {"masterFilename": master_name, "masterUrl": f"/static/output/{master_name}",
                               "masterSizeBytes": master_path.stat().st_size, "masterCodec": "prores"}

        _check_cancel(job)
        job.result = {
            "filename": out_name,
            "url": f"/static/output/{out_name}",
            "path": rel_to_root(out_path),
            "duration": round(final_dur, 2),
            "expectedDuration": round(total, 2),
            "sizeBytes": out_path.stat().st_size,
            "resolution": f"{out_w}x{out_h}",
            "platform": req.platform,
            "resolutionTier": req.resolution,
            "quality": req.quality,
            "fadeMs": req.fadeMs,
            "leadTrimmed": lead_trimmed,
            "phraseAyahs": phrase_ayahs,  # ayat shown a few words at a time
            "firstTextEnd": round(shown[0].end, 3),
            "warnings": warnings,
            "audioMetrics": audio_metrics,
            "videoCodec": v.get("codec_name"),
            "audioCodec": a.get("codec_name"),
            "surah": req.surah,
            "fromAyah": req.fromAyah,
            "toAyah": req.toAyah,
            "reciter": req.reciter,
            "translation": translation_meta["name"] if translation_meta.get("languageCode") else "None",
            "ayahSegments": [
                {"ayah": s.ayah, "start": round(s.start, 3), "end": round(s.end, 3),
                 "duration": round(s.duration, 3)}
                for s in segments
            ],
            **light_result,
            **archival_result,
        }
        job.state = "succeeded"
        job.stage = "Done"
        job.progress = 1.0
        job.detail = "Video generated successfully"

        # diagnostic exports: final continuous WAV + boundary timestamp report
        try:
            diag = ROOT / "temp" / "audio_tests"
            diag.mkdir(parents=True, exist_ok=True)
            shutil.copy2(combined_wav, diag / "final_recitation.wav")
            report = {
                "video": out_name,
                "audioMode": audio_mode,
                "surahStart": round(surah_start_s, 3) if audio_mode == "surah" else None,
                "surahFile": str(surah_file) if audio_mode == "surah" else None,
                "width": out_w,
                "height": out_h,
                "totalDuration": round(total, 3),
                "boundaries": [
                    {"ayah": s.ayah, "start": round(s.start, 3), "end": round(s.end, 3)}
                    for s in segments
                ],
            }
            (diag / "timestamps.json").write_text(
                json.dumps(report, indent=1), encoding="utf-8"
            )
        except Exception:
            pass  # diagnostics must never fail the render
    except JobError as exc:
        job.diagnostics.append(str(exc))
        job.state = "failed" if not job.cancel_requested else "canceled"
        job.error = str(exc)
        job.stage = "Canceled" if job.cancel_requested else "Failed"
    except EncodeError as exc:
        job.diagnostics.append(str(exc))
        if job.cancel_requested:
            job.state = "canceled"
            job.stage = "Canceled"
        else:
            job.state = "failed"
            job.stage = "Encoding failed"
            job.error = str(exc)
    except Exception as exc:  # noqa: BLE001
        job.diagnostics.append(f"{type(exc).__name__}: {exc}")
        job.state = "canceled" if job.cancel_requested else "failed"
        job.stage = "Canceled" if job.cancel_requested else "Failed"
        job.error = None if job.cancel_requested else f"{type(exc).__name__}: {exc}"
    finally:
        job.proc = None
        job.finished_at = time.time() if job.state in ("succeeded", "failed", "canceled") else None
        if job.state != "succeeded":
            for path in output_paths:
                path.unlink(missing_ok=True)
        shutil.rmtree(tmp, ignore_errors=True)
        if slot_acquired:
            _render_slot.release()


def get_surah_name(n: int) -> str:
    from app.services.quran import get_surah

    return get_surah(n)["englishName"]
