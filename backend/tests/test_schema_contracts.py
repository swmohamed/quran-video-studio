"""Collected schema contract tests for the editor/render boundary."""
import pytest
from pydantic import ValidationError

from app.models.schemas import BackgroundSettings, RenderRequest
from app.services import backgrounds
from app.services import stock


def test_background_clip_contract_and_authoritative_order() -> None:
    background = BackgroundSettings.model_validate({
        "id": "legacy-fallback",
        "clips": [
            {"id": "first", "sourceId": "ocean", "trimStart": 1.5, "trimEnd": 8},
            {"id": "second", "sourceId": "dawn", "trimStart": 0, "trimEnd": 0},
        ],
    })

    assert [clip.sourceId for clip in background.clips] == ["ocean", "dawn"]
    assert background.id == "legacy-fallback"


def test_background_id_remains_valid_without_timeline() -> None:
    background = BackgroundSettings.model_validate({"id": "night-sky"})
    assert background.id == "night-sky"
    assert background.clips == []


def test_render_request_rejects_invalid_clip_trim() -> None:
    with pytest.raises(ValidationError):
        RenderRequest.model_validate({
            "surah": 1,
            "fromAyah": 1,
            "toAyah": 1,
            "background": {
                "id": "night-sky",
                "clips": [{"id": "bad", "sourceId": "ocean", "trimStart": -1, "trimEnd": 2}],
            },
        })


def test_background_metadata_cache_uses_file_signature(tmp_path, monkeypatch) -> None:
    media = tmp_path / "clip.mp4"
    media.write_bytes(b"not-a-real-video-but-stat-able")
    probes: list[object] = []
    monkeypatch.setattr(backgrounds.tools, "probe_json", lambda path: probes.append(path) or {
        "format": {"duration": "12.34"},
        "streams": [{"codec_type": "video", "width": 1920, "height": 1080}],
    })

    metadata: dict[str, dict] = {}
    assert backgrounds._duration_from_cache(media, False, metadata) == 12.34
    assert backgrounds._duration_from_cache(media, False, metadata) == 12.34
    assert probes == [media]
    assert metadata["backgrounds/clip.mp4"]["width"] == 1920
    assert metadata["backgrounds/clip.mp4"]["height"] == 1080


def test_stock_rendition_cache_keeps_url_variants_and_removes_failed_parts(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(stock, "BACKGROUNDS_DIR", tmp_path)
    monkeypatch.setattr(backgrounds, "THUMBS_DIR", tmp_path / "thumbs")
    monkeypatch.setattr(stock.tools, "probe_json", lambda _path: {
        "format": {"duration": "0.04"},
        "streams": [{"codec_type": "video", "width": 2160, "height": 3840}],
    })

    calls: list[str] = []

    class Response:
        def __init__(self, url: str, chunks: list[bytes]) -> None:
            self.url = url
            self.chunks = chunks

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def raise_for_status(self) -> None:
            pass

        def iter_content(self, chunk_size: int):
            yield from self.chunks

    def fake_get(url: str, **_kwargs):
        calls.append(url)
        return Response(url, [b"x" * 2048])

    monkeypatch.setattr(stock.requests, "get", fake_get)
    old_legacy = tmp_path / "stock-pexels-42.jpg"
    old_legacy.write_bytes(b"legacy rendition")
    low_url = "https://images.pexels.com/photos/42/low.jpg"
    high_url = "https://images.pexels.com/photos/42/original.jpg"

    first = stock.download("pexels", "42", low_url, "image")
    same = stock.download("pexels", "42", low_url, "image")
    upgraded = stock.download("pexels", "42", high_url, "image")

    assert first["id"] == same["id"]
    assert first["id"] != upgraded["id"]
    assert first["id"] != old_legacy.stem
    assert calls == [low_url, high_url]
    assert (tmp_path / f"{first['id']}.jpg").exists()
    assert (tmp_path / f"{upgraded['id']}.jpg").exists()

    monkeypatch.setattr(stock, "MAX_UPLOAD_BYTES", 10)
    with pytest.raises(stock.StockError, match="200 MB"):
        stock.download("pexels", "43", "https://images.pexels.com/photos/43/oversize.jpg", "image")
    assert not list(tmp_path.glob("*.part*"))


def test_stock_source_choice_prefers_best_usable_rendition() -> None:
    files = [
        {"file_type": "video/mp4", "link": "fhd.mp4", "width": 1080, "height": 1920, "file_size": 20 * 1024 * 1024},
        {"file_type": "video/mp4", "link": "uhd.mp4", "width": 2160, "height": 3840, "file_size": 120 * 1024 * 1024},
        {"file_type": "video/mp4", "link": "oversize.mp4", "width": 4320, "height": 7680, "file_size": 250 * 1024 * 1024},
    ]
    assert stock._preferred_video_file(files, "portrait", "fhd")["link"] == "uhd.mp4"
    assert stock._preferred_video_file(files, "portrait", "uhd")["link"] == "uhd.mp4"
    assert stock._preferred_video_file(
        [{"file_type": "video/mp4", "link": "too-large.mp4", "width": 2160,
          "height": 3840, "file_size": 250 * 1024 * 1024}],
        "portrait", "fhd",
    ) is None


def test_pixabay_derivative_does_not_claim_original_dimensions(monkeypatch) -> None:
    class Response:
        def raise_for_status(self) -> None:
            pass

        def json(self) -> dict:
            return {"hits": [{
                "id": 7,
                "fullHDURL": "https://cdn.pixabay.com/photo/full-hd.jpg",
                "largeImageURL": "https://cdn.pixabay.com/photo/large.jpg",
                "imageWidth": 6000,
                "imageHeight": 4000,
                "webformatURL": "https://cdn.pixabay.com/photo/thumb.jpg",
            }]}

    monkeypatch.setattr(stock.requests, "get", lambda *_args, **_kwargs: Response())
    result = stock._search_pixabay("key", "waves", "landscape", "image", 1)

    assert result[0]["url"] == "https://cdn.pixabay.com/photo/full-hd.jpg"
    assert result[0]["width"] is None
    assert result[0]["height"] is None
