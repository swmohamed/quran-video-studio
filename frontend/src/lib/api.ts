import type {
  AudioDuration,
  Ayah,
  BackgroundEntry,
  FontCatalog,
  HealthReport,
  AiSettingsPublic,
  JobSnapshot,
  Preset,
  PreviewTimeline,
  PreviewLayout,
  PreviewLayoutRequest,
  Reciter,
  StockItem,
  BackgroundSetResult,
  BackgroundStyle,
  SurahMeta,
  TranslationMeta,
} from "../types";

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body?.detail) msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* keep default */
    }
    throw Object.assign(new Error(msg), { status: res.status });
  }
  return res.json() as Promise<T>;
}

function previewLayout(res: Response): Promise<PreviewLayout> {
  return json<Record<string, number>>(res).then((raw) => ({
    cardLeft: raw.cardLeft ?? raw.card_left,
    cardTop: raw.cardTop ?? raw.card_top,
    cardWidth: raw.cardWidth ?? raw.card_w,
    cardHeight: raw.cardHeight ?? raw.card_h,
    innerTop: raw.innerTop ?? raw.inner_top,
    innerHeight: raw.innerHeight ?? raw.inner_h,
    arabicFontSize: raw.arabicFontSize ?? raw.ar_size,
    translationFontSize: raw.translationFontSize ?? raw.tr_size,
    headerBottom: raw.headerBottom ?? raw.header_bottom,
  }));
}

export const api = {
  health: () => fetch("/api/health").then((r) => json<HealthReport>(r)),
  surahs: () => fetch("/api/surahs").then((r) => json<{ surahs: SurahMeta[] }>(r)),
  surah: (n: number) =>
    fetch(`/api/surahs/${n}`).then((r) => json<{ surah: SurahMeta; ayahs: Ayah[] }>(r)),
  reciters: () => fetch("/api/reciters").then((r) => json<{ reciters: Reciter[] }>(r)),
  translations: () =>
    fetch("/api/translations").then((r) => json<{ translations: TranslationMeta[]; quranTextSource: string }>(r)),
  presets: () => fetch("/api/presets").then((r) => json<{ presets: Preset[] }>(r)),
  fonts: () => fetch("/api/fonts").then((r) => json<FontCatalog>(r)),
  backgrounds: () => fetch("/api/backgrounds").then((r) => json<{ backgrounds: BackgroundEntry[] }>(r)),
  uploadBackground: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return fetch("/api/background/upload", { method: "POST", body: form }).then((r) =>
      json<BackgroundEntry>(r),
    );
  },
  stockStatus: () =>
    fetch("/api/stock/status").then((r) => json<{ providers: { pexels: boolean; pixabay: boolean } }>(r)),
  stockSearch: (
    q: string,
    provider: string,
    orientation: string,
    kind: "image" | "video",
    audioDuration?: number | null,
    resolution: "light" | "fhd" | "uhd" = "fhd",
    signal?: AbortSignal,
  ) => {
    const dur =
      audioDuration != null && audioDuration > 0 ? `&audioDuration=${encodeURIComponent(String(audioDuration))}` : "";
    return fetch(
      `/api/stock/search?q=${encodeURIComponent(q)}&provider=${provider}` +
        `&orientation=${orientation}&kind=${kind}&resolution=${resolution}${dur}`,
      { signal },
    ).then((r) => json<{ provider: string; kind: string; items: StockItem[] }>(r));
  },
  audioDuration: (req: { surah: number; fromAyah: number; toAyah: number; reciter: string }) =>
    fetch(
      `/api/preview/duration?surah=${req.surah}&fromAyah=${req.fromAyah}&toAyah=${req.toAyah}` +
        `&reciter=${encodeURIComponent(req.reciter)}`,
    ).then((r) => json<AudioDuration>(r)),
  stockDownload: (item: StockItem) =>
    fetch("/api/stock/download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        provider: item.provider,
        id: item.id,
        url: item.url,
        kind: item.kind,
        name: item.name,
      }),
    }).then((r) => json<BackgroundEntry>(r)),
  render: (settings: unknown) =>
    fetch("/api/render", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(settings),
    }).then((r) => json<{ jobId: string }>(r)),
  backgroundSet: (req: {
    style: BackgroundStyle;
    platform: string;
    audioDuration?: number | null;
    excludeIds?: string[];
    replaceIndex?: number;
    familyId?: string;
    rotate?: number;
    useAi?: boolean;
    categories?: string[];
    traits?: string[];
  }) =>
    fetch("/api/background-sets", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        style: req.style,
        platform: req.platform,
        audioDuration: req.audioDuration ?? undefined,
        excludeIds: req.excludeIds ?? [],
        replaceIndex: req.replaceIndex,
        familyId: req.familyId,
        rotate: req.rotate ?? 0,
        useAi: req.useAi ?? false,
        categories: req.categories ?? [],
        traits: req.traits ?? [],
      }),
    }).then((r) => json<BackgroundSetResult>(r)),
  aiSettings: () => fetch("/api/ai/settings").then((r) => json<AiSettingsPublic>(r)),
  saveAiSettings: (patch: Partial<AiSettingsPublic> & { apiKey?: string }) =>
    fetch("/api/ai/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }).then((r) => json<AiSettingsPublic>(r)),
  testAi: (patch: {
    provider?: AiSettingsPublic["provider"];
    baseUrl?: string;
    protocol?: AiSettingsPublic["protocol"];
    model?: string;
    apiKey?: string;
  }) =>
    fetch("/api/ai/test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }).then((r) => json<{ ok: boolean; message: string; protocol?: string; endpoint?: string }>(r)),
  previewLayout: (req: PreviewLayoutRequest, signal?: AbortSignal) =>
    fetch("/api/preview/layout", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req),
      signal,
    }).then(previewLayout),
  previewTimeline: (req: { surah: number; fromAyah: number; toAyah: number; reciter: string }, signal?: AbortSignal) =>
    fetch("/api/preview/timeline", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req),
      signal,
    }).then((r) => json<PreviewTimeline>(r)),
  job: (id: string) => fetch(`/api/render/${id}`).then((r) => json<JobSnapshot>(r)),
  cancelJob: (id: string) =>
    fetch(`/api/render/${id}/cancel`, { method: "POST" }).then((r) => json<{ ok: boolean }>(r)),
  downloadUrl: (id: string) => `/api/render/${id}/download`,
};
