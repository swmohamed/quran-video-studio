from pathlib import Path
import subprocess

from PIL import Image, ImageDraw

from app.core.ffmpeg import FFmpegNotFound, tools
from app.models.schemas import RenderRequest
from app.renderer.encode import (
    QUALITY_TIERS,
    _overlay_prep,
    build_args,
    build_filter_complex,
    build_prores_args,
)
from app.renderer.timeline import Segment


def _segment() -> Segment:
    return Segment(surah=1, ayah=1, audio_path=Path("audio.wav"), duration=2.0, start=0.0, end=2.0, card_path=Path("card.png"))


def test_fade_argument_is_authoritative():
    graph = build_filter_complex("[0:v]null[bgv]", [_segment()], 0.42)
    assert "d=0.420" in graph


def test_quality_tiers_are_meaningfully_distinct():
    assert QUALITY_TIERS["max"]["crf"] < QUALITY_TIERS["social"]["crf"] < QUALITY_TIERS["high"]["crf"] < QUALITY_TIERS["small"]["crf"]
    assert QUALITY_TIERS["max"]["audio_bitrate"] != QUALITY_TIERS["small"]["audio_bitrate"]


def test_social_encode_has_recompression_headroom_and_two_second_gop():
    args = build_args(
        "[0:v]null[bgv]", ["-i", "bg.mkv"], Path("a.wav"), Path("p.png"),
        [], 3.0, Path("out.mp4"), quality="social",
    )
    joined = " ".join(args)
    assert "-preset slow -crf 16" in joined
    assert "-g 60 -keyint_min 30 -refs 4" in joined
    assert "-pix_fmt yuv420p" in joined
    assert "-color_range tv -colorspace bt709" in joined


def test_existing_quality_tiers_do_not_gain_forced_gop():
    for quality in ("max", "high", "small"):
        args = build_args(
            "[0:v]null[bgv]", ["-i", "bg.mkv"], Path("a.wav"), Path("p.png"),
            [], 3.0, Path("out.mp4"), quality=quality,
        )
        assert "-g" not in args
        assert "-keyint_min" not in args


def test_delivery_encode_declares_color_audio_and_pixel_contract():
    args = build_args("[0:v]null[bgv]", ["-i", "bg.mkv"], Path("a.wav"), Path("p.png"), [], 3.0, Path("out.mp4"))
    joined = " ".join(args)
    assert "-pix_fmt yuv420p" in joined
    assert "-colorspace bt709" in joined
    assert "-ar 44100 -ac 2" in joined
    assert "-map_metadata -1 -map_chapters -1" in joined


def test_scaled_rgba_overlays_use_premultiplied_alpha():
    graph = _overlay_prep("", (540, 960))
    assert graph.index("premultiply=inplace=1") < graph.index("scale=540:960")
    assert graph.index("scale=540:960") < graph.index("unpremultiply=inplace=1")


def test_native_rgba_overlays_skip_unneeded_alpha_conversion():
    assert _overlay_prep("", None) == "format=rgba"


def test_ffmpeg_scaled_rgba_keeps_ink_color_at_antialiased_edges(tmp_path):
    """Transparent black must not bleed into a downscaled glyph edge."""
    source = tmp_path / "ink.png"
    image = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    ink = (238, 233, 223, 255)
    ImageDraw.Draw(image).rectangle((9, 4, 22, 27), fill=ink)
    image.save(source)
    try:
        ffmpeg = tools.ffmpeg
    except FFmpegNotFound:
        return
    proc = subprocess.run(
        [
            ffmpeg, "-v", "error", "-i", str(source),
            "-vf", _overlay_prep("", (13, 13)),
            "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgba", "-",
        ],
        capture_output=True,
        timeout=20,
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    output = Image.frombytes("RGBA", (13, 13), proc.stdout)
    edges = [pixel for pixel in output.get_flattened_data() if 10 < pixel[3] < 245]
    assert edges
    assert min(pixel[0] for pixel in edges) >= ink[0] - 10
    assert min(pixel[1] for pixel in edges) >= ink[1] - 10
    assert min(pixel[2] for pixel in edges) >= ink[2] - 10


def test_archival_fields_are_optional_and_compatible():
    req = RenderRequest(surah=1, fromAyah=1, toAyah=1)
    assert req.archivalMaster is False
    assert req.archivalProfile == "prores_hq"
    assert RenderRequest(surah=1, fromAyah=1, toAyah=1, quality="social").quality == "social"


def test_prores_master_uses_direct_10_bit_output_without_h264_or_yuv420():
    args = build_prores_args(
        "[0:v]null[bgv]", ["-i", "bg.mkv"], Path("a.wav"), Path("p.png"),
        [_segment()], 3.0, Path("master.mov"), fade=0.28, profile="prores_hq",
    )
    graph = args[args.index("-filter_complex") + 1]
    assert "format=yuv422p10le[vout]" in graph
    assert "yuv420p" not in graph
    assert args[args.index("-c:v") + 1] == "prores_ks"
    assert args[args.index("-pix_fmt") + 1] == "yuv422p10le"
    assert "libx264" not in args
    assert "-crf" not in args


def test_composed_mkv_uses_stream_loop_not_image_loop():
    from app.renderer.background import background_input_args

    mkv = background_input_args(Path("temp/job/bg_sequence.mkv"), 40.0)
    assert mkv[:3] == ["-stream_loop", "-1", "-i"]
    assert "-loop" not in mkv
    jpg = background_input_args(Path("still.jpg"), 20.0)
    assert jpg[:2] == ["-loop", "1"]


def test_background_filter_preserves_rgb_and_normalizes_sample_aspect_ratio():
    from app.models.schemas import BackgroundSettings
    from app.renderer.background import background_filter

    graph = background_filter(BackgroundSettings(saturation=90), 1080, 1920)
    assert "colorchannelmixer=" in graph
    assert "hue=" not in graph
    assert "setsar=1" in graph
    assert graph.index("colorchannelmixer=") < graph.index("drawbox=")


def test_background_blur_uses_css_standard_deviation_directly():
    from app.models.schemas import BackgroundSettings
    from app.renderer.background import background_filter

    graph = background_filter(BackgroundSettings(blur=12), 1080, 1920)
    assert "gblur=sigma=12.00" in graph


def test_background_blur_scales_with_output_resolution():
    from app.models.schemas import BackgroundSettings
    from app.renderer.background import background_filter

    settings = BackgroundSettings(blur=12)
    assert "gblur=sigma=6.00" in background_filter(
        settings, 540, 960, blur_scale=0.5,
    )
    assert "gblur=sigma=24.00" in background_filter(
        settings, 2160, 3840, blur_scale=2.0,
    )


def test_job_output_geometry_carries_effect_scale_for_main_and_light_copy():
    from app.renderer.jobs import _output_geometry

    assert _output_geometry("tiktok", "fhd") == (1080, 1920, 1.0)
    assert _output_geometry("tiktok", "uhd") == (2160, 3840, 2.0)
    assert _output_geometry("tiktok", "light") == (540, 960, 0.5)
    # Width-derived inference would be wrong across different platform bases.
    assert _output_geometry("youtube", "light") == (960, 540, 0.5)
