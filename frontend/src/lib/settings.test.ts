import { describe, expect, it } from "vitest";
import { DEFAULT_SETTINGS, SETTINGS_SCHEMA_VERSION, SETTINGS_STORAGE_KEY, loadSettings, migrateSettings, saveSettings } from "./settings";

describe("settings migration", () => {
  it("loads legacy unversioned settings from the v2 key", () => {
    localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify({ surah: 2, background: { id: "ocean" } }));
    const loaded = loadSettings();
    expect(loaded.surah).toBe(2);
    expect(loaded.background.id).toBe("ocean");
    expect(loaded.background.clips).toEqual([]);
    expect(loaded.text.card.widthPct).toBe(DEFAULT_SETTINGS.text.card.widthPct);
  });

  it("normalizes malformed clips and makes valid clips authoritative", () => {
    const loaded = migrateSettings({
      background: {
        id: "legacy-fallback",
        clips: [
          null,
          { id: "same", sourceId: " mountains ", trimStart: -2, trimEnd: 5 },
          { id: "same", source_id: "ocean", trim_start: 4, trim_end: 2 },
          { id: "missing-source", trimStart: 0, trimEnd: 1 },
        ],
      },
    });
    expect(loaded.background.id).toBe("mountains");
    expect(loaded.background.clips).toEqual([
      { id: "same", sourceId: "mountains", trimStart: 0, trimEnd: 5 },
      { id: "same-2", sourceId: "ocean", trimStart: 4, trimEnd: 0 },
    ]);
  });

  it("persists a versioned envelope under the existing key", () => {
    saveSettings(DEFAULT_SETTINGS);
    const stored = JSON.parse(localStorage.getItem(SETTINGS_STORAGE_KEY) ?? "null");
    expect(stored.version).toBe(SETTINGS_SCHEMA_VERSION);
    expect(stored.settings.background.id).toBe("night-sky");
  });
});
