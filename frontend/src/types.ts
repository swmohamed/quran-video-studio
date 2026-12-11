export interface SurahMeta {
  number: number;
  arabicName: string;
  englishName: string;
  englishNameTranslation: string;
  revelationType: string;
  ayahCount: number;
}

export interface Ayah {
  surah: number;
  ayah: number;
  arabic: string;
  translations: Record<string, string>;
  qpcMarker?: {
    page: number;
    cp: string;
    char: string;
    font: string;
  };
}

export interface ReciterVersion {
  id: string;
  label: string;
  mode: "continuous" | "verses";
}

export interface Reciter {
  id: string;
  name: string;
  arabicName?: string;
  defaultVersion: string;
  cachedAudioCount: number;
  versions: ReciterVersion[];
}

export interface TranslationMeta {
  id: string;
  name: string;
  language: string;
  languageCode: string | null;
  direction: string;
  translator: string | null;
  attribution?: string;
}

export interface BackgroundEntry {
  id: string;
  file: string;
  kind: "video" | "image";
  uploaded: boolean;
  name: string;
  url: string;
  thumb?: string;
  duration?: number;
  width?: number;
  height?: number;
}

export interface StockItem {
  provider: "pexels" | "pixabay";
  id: string;
  kind: "image" | "video";
  thumb: string | null;
  preview: string | null;
  url: string;
  width: number | null;
  height: number | null;
  duration: number | null;
  orientation: "portrait" | "landscape" | "square" | null;
  author: string;
  name: string;
  queryScore?: number;
  suitScore?: number;
  tags?: string;
  matchQuery?: string;
  matchTheme?: string;
  matchReason?: string;
  matchAyah?: number;
  matchDuration?: number | null;
}

export type BackgroundStyle = "nature" | "symbolic" | "mixed";

export interface BackgroundSetClip {
  index: number;
  query: string;
  theme: string;
  reason: string;
  duration: number | null;
  item: StockItem | null;
}

export interface BackgroundSetResult {
  style: BackgroundStyle;
  family: string;
  label: string;
  mood: string;
  categories: string[];
  traits: string[];
  note: string;
  source: "style" | "ai-refine";
  queries: string[];
  clips: BackgroundSetClip[];
  items: StockItem[];
}

export type AiProvider = "openai" | "anthropic" | "custom";
export type AiProtocol = "auto" | "openai_responses" | "openai_chat" | "anthropic_messages";

export interface AiSettingsPublic {
  enabled: boolean;
  provider: AiProvider;
  baseUrl: string;
  protocol: AiProtocol;
  model: string;
  hasKey: boolean;
  apiKeyMasked: string;
}

export interface AudioDuration {
  duration: number;
  estimated: boolean;
  source: "timestamps" | "verses" | "estimate";
  segments?: { ayah: number; at?: number; duration?: number }[];
}

export interface Preset {
  id: string;
  name: string;
  description: string;
  settings: {
    background?: Partial<BackgroundSettings>;
    text?: Partial<TextSettings>;
    fadeMs?: number;
  };
}

export interface BackgroundClip {
  id: string;
  sourceId: string;
  trimStart: number;
  trimEnd: number;
}

export interface BackgroundSettings {
  id: string;
  brightness: number;
  contrast: number;
  saturation: number;
  blur: number;
  darkOverlay: number;
  position: "top" | "center" | "bottom";
  clips: BackgroundClip[];
  crossfade: boolean;
  transitionDuration: number;
}

export interface CardSettings {
  visible: boolean;
  color: string;
  opacity: number;
  radius: number;
  borderWidth: number;
  borderColor: string;
  widthPct: number;
  padding: number;
  positionPct: number;
}

export interface ArabicTextSettings {
  font: string;
  size: number;
  color: string;
  lineHeight: number;
  offsetX: number;
  offsetY: number;
}

export interface TranslationTextSettings {
  font: string;
  size: number;
  color: string;
  lineHeight: number;
  offsetX: number;
  offsetY: number;
}

export interface HeaderSettings {
  show: boolean;
  showArabic: boolean;
  showEnglish: boolean;
  showNumber: boolean;
  topPct: number;
  size: number;
  gap: number;
  color: string;
  lineHeight: number;
  /** Surah-name font id; empty or missing = the verse font, drawn bold. */
  arabicFont?: string;
}

export interface TextSettings {
  card: CardSettings;
  arabic: ArabicTextSettings;
  translation: TranslationTextSettings;
  header: HeaderSettings;
  showAyahNumber: boolean;
  refColor: string;
  outline: boolean;
}

export interface EditorSettings {
  surah: number;
  fromAyah: number;
  toAyah: number;
  reciter: string;
  translation: string;
  platform: string;
  resolution: "light" | "fhd" | "uhd";
  quality: "max" | "social" | "high" | "small";
  withLight: boolean;
  background: BackgroundSettings;
  text: TextSettings;
  fadeMs: number;
}

export type JobState = "queued" | "running" | "succeeded" | "failed" | "canceled";

export interface JobSnapshot {
  id: string;
  state: JobState;
  stage: string;
  progress: number;
  detail: string;
  error: string | null;
  result: RenderResult | null;
  queuePosition?: number;
  warnings?: string[];
}

export interface PreviewLayoutRequest {
  surah: number;
  fromAyah: number;
  toAyah: number;
  reciter: string;
  width: number;
  height: number;
  text: TextSettings;
  translationId?: string;
  translationLanguageCode?: string | null;
  ayahs: { surah: number; ayah: number; arabic: string; translationText?: string | null }[];
}

/** Fixed geometry computed by the renderer for the complete ayah selection. */
export interface PreviewLayout {
  cardLeft: number;
  cardTop: number;
  cardWidth: number;
  cardHeight: number;
  innerTop?: number;
  innerHeight?: number;
  arabicFontSize: number;
  translationFontSize: number;
  headerBottom?: number;
}

export interface RenderResult {
  filename: string;
  url: string;
  path: string;
  duration: number;
  expectedDuration: number;
  sizeBytes: number;
  resolution: string;
  videoCodec: string;
  audioCodec: string;
  surah: number;
  fromAyah: number;
  toAyah: number;
  reciter: string;
  translation: string;
  platform: string;
  resolutionTier: string;
  lightFilename?: string;
  lightUrl?: string;
  lightSizeBytes?: number;
  lightResolution?: string;
  dualFilename?: string;
  dualUrl?: string;
  dualSizeBytes?: number;
  masterFilename?: string;
  masterUrl?: string;
  masterSizeBytes?: number;
  masterResolution?: string;
  warnings?: string[];
  queuePosition?: number;
  ayahSegments: { ayah: number; start: number; end: number; duration: number }[];
}

export interface HealthReport {
  ffmpeg: { ok: boolean; version?: string; error?: string };
  dataOk: boolean;
  dataError: string | null;
  fonts: Record<string, boolean>;
}

export interface VersesSeg {
  ayah: number;
  offset: number;
  duration: number;
  audioUrl: string;
}

export interface SurahSeg {
  ayah: number;
  at: number;
}

export interface PreviewTimeline {
  mode: "verses" | "surah";
  surah: number;
  reciter: string;
  segments: { ayah: number; at?: number; offset?: number; duration?: number; audioUrl?: string }[];
  total: number;
  estimated: boolean;
  url?: string;
  offset?: number;
  duration?: number;
}

export interface FontCatalog {
  arabic: { id: string; name: string; file: string }[];
  latin: { id: string; name: string; file: string }[];
}
