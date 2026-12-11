import type { BackgroundClip, EditorSettings, Preset } from "../types";
import { DEFAULT_PLATFORM } from "./formats";

export const DEFAULT_SETTINGS: EditorSettings = {
  surah: 89,
  fromAyah: 6,
  toAyah: 12,
  reciter: "alafasy",
  translation: "en-sahih",
  platform: DEFAULT_PLATFORM,
  resolution: "fhd",
  quality: "social",
  withLight: true,
  background: {
    id: "night-sky",
    brightness: 80,
    contrast: 100,
    saturation: 90,
    blur: 0,
    darkOverlay: 42,
    position: "center",
    clips: [],
    crossfade: true,
    transitionDuration: 0.5,
  },
  text: {
    card: {
      visible: true,
      color: "#0a0c12",
      opacity: 70,
      radius: 24,
      borderWidth: 0,
      borderColor: "#c9a45c",
      widthPct: 92,
      padding: 32,
      positionPct: 52,
    },
    arabic: { font: "notonaskh", size: 68, color: "#f5f1e8", lineHeight: 1.85, offsetX: 0, offsetY: 0 },
    translation: { font: "inter", size: 40, color: "#d8d2c4", lineHeight: 1.5, offsetX: 0, offsetY: 0 },
    header: { show: true, showArabic: true, showEnglish: true, showNumber: true, topPct: 7, size: 64, gap: 18, color: "#f5f1e8", lineHeight: 1.2 },
    showAyahNumber: true,
    refColor: "#c9a45c",
    outline: false,
  },
  fadeMs: 280,
};

export const SETTINGS_STORAGE_KEY = "qvs.settings.v2";
export const SETTINGS_SCHEMA_VERSION = 4;

type StoredSettings = {
  version: number;
  settings: unknown;
};

export function migrateSettings(value: unknown): EditorSettings {
  const payload = unwrapStoredSettings(value);
  const saved = isPlainObject(payload) ? payload as Partial<EditorSettings> : {};
  const savedBackground = isPlainObject(saved.background) ? saved.background : undefined;
  const safeSaved = { ...saved, background: savedBackground };
  const merged = deepMerge(structuredClone(DEFAULT_SETTINGS), safeSaved);

  // v4: the bundled Amiri puts harakat on the wrong letters, so settings saved
  // before v4 that still use it move to Noto Naskh (Arabic) and Inter (English).
  if (storedVersion(value) < 4) {
    if (merged.text.arabic.font === "amiri") merged.text.arabic.font = "notonaskh";
    if (merged.text.translation.font === "amiri") merged.text.translation.font = "inter";
  }

  if (savedBackground && typeof savedBackground.transitionDuration !== "number") {
    merged.background.crossfade = true;
    merged.background.transitionDuration = 0.5;
  }

  merged.background.clips = normalizeClips(savedBackground?.clips);
  if (merged.background.clips.length > 0) {
    // The timeline is canonical. `background.id` remains the legacy fallback only.
    merged.background.id = merged.background.clips[0].sourceId;
  } else if (typeof merged.background.id !== "string" || !merged.background.id.trim()) {
    merged.background.id = DEFAULT_SETTINGS.background.id;
  }

  return merged;
}

export function loadSettings(): EditorSettings {
  try {
    const raw = localStorage.getItem(SETTINGS_STORAGE_KEY);
    return raw ? migrateSettings(JSON.parse(raw)) : structuredClone(DEFAULT_SETTINGS);
  } catch {
    return structuredClone(DEFAULT_SETTINGS);
  }
}

export function saveSettings(settings: EditorSettings): boolean {
  try {
    const stored: StoredSettings = { version: SETTINGS_SCHEMA_VERSION, settings: migrateSettings({ version: SETTINGS_SCHEMA_VERSION, settings }) };
    localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(stored));
    return true;
  } catch {
    return false;
  }
}

export function applyPreset(base: EditorSettings, preset: Preset): EditorSettings {
  const next = structuredClone(base);
  const merged = deepMerge(structuredClone(DEFAULT_SETTINGS), preset.settings as Partial<EditorSettings>);
  const clips = normalizeClips(base.background.clips);
  next.background = {
    ...merged.background,
    clips,
    crossfade: base.background.crossfade,
    transitionDuration: base.background.transitionDuration,
    id: clips[0]?.sourceId ?? merged.background.id,
  };
  next.text = {
    ...merged.text,
    arabic: {
      ...merged.text.arabic,
      offsetX: base.text.arabic.offsetX ?? 0,
      offsetY: base.text.arabic.offsetY ?? 0,
    },
    translation: {
      ...merged.text.translation,
      offsetX: base.text.translation.offsetX ?? 0,
      offsetY: base.text.translation.offsetY ?? 0,
    },
  };
  next.fadeMs = merged.fadeMs;
  return next;
}

function storedVersion(value: unknown): number {
  return isPlainObject(value) && typeof value.version === "number" ? value.version : 0;
}

function unwrapStoredSettings(value: unknown): unknown {
  if (!isPlainObject(value)) return value;
  if (typeof value.version === "number" && "settings" in value) return value.settings;
  return value;
}

function normalizeClips(value: unknown): BackgroundClip[] {
  if (!Array.isArray(value)) return [];
  const seen = new Set<string>();
  const clips: BackgroundClip[] = [];

  for (const item of value) {
    if (!isPlainObject(item)) continue;
    const sourceId = stringValue(item.sourceId) ?? stringValue(item.source_id);
    if (!sourceId) continue;
    const proposedId = stringValue(item.id) ?? `clip-${clips.length + 1}`;
    let id = proposedId;
    for (let suffix = 2; seen.has(id); suffix += 1) id = `${proposedId}-${suffix}`;
    seen.add(id);

    const trimStart = nonNegativeNumber(item.trimStart) ?? nonNegativeNumber(item.trim_start) ?? 0;
    const rawEnd = nonNegativeNumber(item.trimEnd) ?? nonNegativeNumber(item.trim_end) ?? 0;
    const trimEnd = rawEnd === 0 || rawEnd > trimStart ? rawEnd : 0;
    clips.push({ id, sourceId, trimStart, trimEnd });
  }
  return clips;
}

function stringValue(value: unknown): string | undefined {
  return typeof value === "string" && value.trim() ? value.trim() : undefined;
}

function nonNegativeNumber(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 ? value : undefined;
}

function isPlainObject(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function deepMerge<T>(base: T, overlay: Partial<T> | undefined): T {
  if (!overlay) return base;
  const out: Record<string, unknown> = { ...(base as Record<string, unknown>) };
  for (const [key, value] of Object.entries(overlay as Record<string, unknown>)) {
    if (value === undefined) continue;
    const baseValue = out[key];
    out[key] = isPlainObject(value) && isPlainObject(baseValue) ? deepMerge(baseValue, value) : value;
  }
  return out as T;
}

export const UI_PREVIEW = {
  localStorageSafeZone: "qvs.preview.safeZone",
  localStoragePlatform: "qvs.preview.platform",
};
