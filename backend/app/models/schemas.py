"""Pydantic schemas for the render request and job status."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Position = Literal["top", "center", "bottom"]
Align = Literal["center", "start"]


class BackgroundClip(BaseModel):
    id: str
    sourceId: str
    trimStart: float = Field(0, ge=0)
    trimEnd: float = Field(0, ge=0)  # 0 = use the rest of the source


class BackgroundSettings(BaseModel):
    id: str = "night-sky"                      # filename stem (builtin or uploaded)
    brightness: int = Field(80, ge=20, le=150)  # percent, 100 = unchanged
    contrast: int = Field(100, ge=20, le=200)
    saturation: int = Field(90, ge=0, le=200)
    blur: int = Field(0, ge=0, le=40)          # px radius
    # Light noise removal (0 = off, 1-10). Grain and sensor noise are what an
    # app's re-encode turns into blocks, above all in dark areas.
    denoise: int = Field(0, ge=0, le=10)
    sharpen: int = Field(0, ge=0, le=100)      # contrast-adaptive sharpening, percent
    darkOverlay: int = Field(42, ge=0, le=90)  # percent black overlay
    position: Position = "center"
    clips: list[BackgroundClip] = Field(default_factory=list)
    crossfade: bool = True
    transitionDuration: float = Field(0.5, ge=0.2, le=1.0)


class CardSettings(BaseModel):
    visible: bool = True
    color: str = "#0a0c12"                     # hex
    opacity: int = Field(70, ge=0, le=100)
    radius: int = Field(24, ge=0, le=64)
    borderWidth: int = Field(0, ge=0, le=6)
    borderColor: str = "#c9a45c"
    widthPct: int = Field(92, ge=50, le=96)    # of 1080
    padding: int = Field(32, ge=16, le=120)
    positionPct: int = Field(52, ge=20, le=80) # vertical center of card


class ArabicTextSettings(BaseModel):
    font: str = "notonaskh"  # bundled Amiri 1.002 misplaces harakat; Naskh places them correctly
    size: int = Field(68, ge=36, le=220)
    color: str = "#f5f1e8"
    weight: int = Field(400, ge=400, le=700)  # variable fonts only (Noto Naskh)
    lineHeight: float = Field(1.85, ge=0, le=5)
    offsetX: float = Field(0, ge=-40, le=40)  # % of canvas width from default
    offsetY: float = Field(0, ge=-40, le=40)  # % of canvas height from default


class TranslationSettings(BaseModel):
    font: str = "inter"
    size: int = Field(40, ge=20, le=64)
    color: str = "#d8d2c4"
    lineHeight: float = Field(1.5, ge=0, le=5)
    offsetX: float = Field(0, ge=-40, le=40)
    offsetY: float = Field(0, ge=-40, le=40)


class HeaderSettings(BaseModel):
    show: bool = True
    showArabic: bool = True
    showEnglish: bool = True
    showNumber: bool = True
    topPct: int = Field(7, ge=3, le=30)  # header top, % of canvas height
    size: int = Field(64, ge=28, le=96)   # Arabic name size at 1080×1920
    gap: int = Field(18, ge=4, le=48)     # space between Arabic and English names
    color: str = "#f5f1e8"               # same ink as the Arabic verse by default
    arabicFont: str = ""                 # empty = same font as the verse, drawn bold
    lineHeight: float = Field(1.2, ge=0, le=5)


class TextSettings(BaseModel):
    card: CardSettings = CardSettings()
    arabic: ArabicTextSettings = ArabicTextSettings()
    translation: TranslationSettings = TranslationSettings()
    header: HeaderSettings = HeaderSettings()
    showAyahNumber: bool = True
    refColor: str = "#c9a45c"
    outline: bool = False
    glow: bool = False         # soft dark shadow behind the text instead of the hard outline


class RenderRequest(BaseModel):
    surah: int = Field(..., ge=1, le=114)
    fromAyah: int = Field(..., ge=1)
    toAyah: int = Field(..., ge=1)
    reciter: str = "alafasy"
    translation: str = "en-sahih"
    platform: Literal["tiktok", "tiktok-landscape", "shorts", "reels", "youtube", "portrait", "square"] = "tiktok"
    resolution: Literal["light", "fhd", "uhd"] = "fhd"  # 0.5x / 1x / 2x of platform dims
    quality: Literal["max", "social", "high", "small"] = "high"  # x264 trade-off tiers
    withLight: bool = False  # also emit a 540-class copy for WhatsApp/small players
    archivalMaster: bool = False  # optional ProRes 422 HQ master (.mov)
    archivalProfile: Literal["prores_hq", "prores_4444"] = "prores_hq"
    background: BackgroundSettings = BackgroundSettings()
    text: TextSettings = TextSettings()
    fadeMs: int = Field(280, ge=120, le=600)
    # Open on a black screen and fade the whole picture in over this many ms (0 = off).
    introFadeMs: int = Field(0, ge=0, le=3000)
    # Hold the plain black screen this many ms before the fade starts (0 = fade at once).
    introBlackMs: int = Field(0, ge=0, le=5000)
    # Cut the quiet before the first word so the recitation starts in the first moment
    # (the first ayah's text is on screen from frame 0 either way).
    trimLeadSilence: bool = False
    # Show each ayah a few words at a time in step with the reciter, from the recording's own
    # word timestamps. An ayah without them, or a video with a translation, shows whole ayat.
    phraseText: bool = False


class PreviewTimelineRequest(BaseModel):
    surah: int = Field(..., ge=1, le=114)
    fromAyah: int = Field(..., ge=1)
    toAyah: int = Field(..., ge=1)
    reciter: str = "alafasy"


class AyahDurationHint(BaseModel):
    ayah: int = Field(..., ge=1)
    duration: float = Field(..., ge=0)


class VisualMatchRequest(BaseModel):
    surah: int = Field(..., ge=1, le=114)
    fromAyah: int = Field(..., ge=1)
    toAyah: int = Field(..., ge=1)
    translation: str = "en-sahih"
    platform: Literal["tiktok", "tiktok-landscape", "shorts", "reels", "youtube", "portrait", "square"] = "tiktok"
    audioDuration: float | None = None
    excludeIds: list[str] = Field(default_factory=list)
    ayahDurations: list[AyahDurationHint] = Field(default_factory=list)
    replaceAyah: int | None = Field(default=None, ge=1)
    useAi: bool = False


class BackgroundSetRequest(BaseModel):
    style: Literal["nature", "symbolic", "mixed", "dark_cinematic"] = "nature"
    platform: Literal["tiktok", "tiktok-landscape", "shorts", "reels", "youtube", "portrait", "square"] = "tiktok"
    audioDuration: float | None = None
    excludeIds: list[str] = Field(default_factory=list)
    replaceIndex: int | None = Field(default=None, ge=0, le=2)
    familyId: str | None = None
    rotate: int = Field(0, ge=0)
    useAi: bool = False
    categories: list[str] = Field(default_factory=list)
    traits: list[str] | None = None


class AiSettingsUpdate(BaseModel):
    enabled: bool | None = None
    provider: Literal["openai", "anthropic", "custom"] | None = None
    baseUrl: str | None = None
    protocol: Literal["auto", "openai_responses", "openai_chat", "anthropic_messages"] | None = None
    model: str | None = None
    apiKey: str | None = None


class AiTestRequest(BaseModel):
    provider: Literal["openai", "anthropic", "custom"] | None = None
    baseUrl: str | None = None
    protocol: Literal["auto", "openai_responses", "openai_chat", "anthropic_messages"] | None = None
    model: str | None = None
    apiKey: str | None = None
