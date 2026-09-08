import type { BackgroundClip, BackgroundEntry } from "../types";
import { clipSequenceOffset, clipUsedDuration, xfadeDuration } from "./bgTimeline";

// Long recitations should fit in one view when the user chooses Fit. Clip
// controls retain their own touch target size at this compact scale.
export const TIMELINE_MIN_PX_PER_SECOND = 2;
export const TIMELINE_MAX_PX_PER_SECOND = 240;
export const TIMELINE_DEFAULT_PX_PER_SECOND = 48;

export function clampPxPerSecond(value: number): number {
  return Math.min(TIMELINE_MAX_PX_PER_SECOND, Math.max(TIMELINE_MIN_PX_PER_SECOND, value));
}

export function fitPxPerSecond(viewportWidth: number, duration: number): number {
  if (!(duration > 0) || !(viewportWidth > 0)) return TIMELINE_DEFAULT_PX_PER_SECOND;
  return clampPxPerSecond(viewportWidth / duration);
}

export function rulerStep(pxPerSecond: number): number {
  const desiredSeconds = 72 / Math.max(1, pxPerSecond);
  const power = 10 ** Math.floor(Math.log10(desiredSeconds));
  const normalized = desiredSeconds / power;
  const nice = normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 5 ? 5 : 10;
  return nice * power;
}

export function rulerTicks(duration: number, pxPerSecond: number): number[] {
  const step = rulerStep(pxPerSecond);
  const count = Math.ceil(Math.max(0, duration) / step);
  return Array.from({ length: count + 1 }, (_, index) => index * step);
}

export function snapTimelineTime(
  value: number,
  candidates: number[],
  pxPerSecond: number,
  thresholdPx = 9,
): number {
  const threshold = thresholdPx / Math.max(1, pxPerSecond);
  let best = Math.max(0, value);
  let distance = threshold + Number.EPSILON;
  for (const candidate of candidates) {
    const nextDistance = Math.abs(candidate - value);
    if (nextDistance <= threshold && nextDistance < distance) {
      best = candidate;
      distance = nextDistance;
    }
  }
  return best;
}

export function clipEdges(
  clips: BackgroundClip[],
  entries: Map<string, BackgroundEntry>,
  crossfade: boolean,
  requested?: number,
): number[] {
  if (!clips.length) return [0];
  const edges = clips.map((_, index) => clipSequenceOffset(clips, index, entries, crossfade, requested));
  const last = clips[clips.length - 1];
  edges.push(edges[edges.length - 1] + clipUsedDuration(last, entries.get(last.sourceId)));
  return edges;
}

export function effectiveFadeInfo(
  clips: BackgroundClip[],
  entries: Map<string, BackgroundEntry>,
  enabled: boolean,
  requested?: number,
): { requested: number; effective: number; constrained: boolean } {
  const wanted = enabled ? Math.max(0, requested ?? 0) : 0;
  const effective = xfadeDuration(clips, entries, enabled, requested);
  return { requested: wanted, effective, constrained: enabled && clips.length > 1 && effective + 0.0001 < wanted };
}

export function reorderInsertion<T>(items: T[], from: number, insertion: number): T[] {
  if (from < 0 || from >= items.length) return items;
  const next = [...items];
  const [item] = next.splice(from, 1);
  const adjusted = Math.max(0, Math.min(next.length, insertion > from ? insertion - 1 : insertion));
  next.splice(adjusted, 0, item);
  return next;
}

export function parseTimelineTime(value: string): number | null {
  const text = value.trim();
  if (!text) return null;
  const parts = text.split(":");
  if (parts.length > 2 || parts.some((part) => part.trim() === "")) return null;
  const numbers = parts.map(Number);
  if (numbers.some((part) => !Number.isFinite(part) || part < 0)) return null;
  // A colon denotes m:ss. Keep the seconds field canonical so an accidental
  // `1:99` does not silently become a different edit point.
  if (parts.length === 2 && numbers[1] >= 60) return null;
  return parts.length === 2 ? numbers[0] * 60 + numbers[1] : numbers[0];
}

export function formatTimelineTime(seconds: number, decimals = 2): string {
  const safe = Number.isFinite(seconds) ? Math.max(0, seconds) : 0;
  const precision = Math.max(0, Math.floor(decimals));
  const rounded = Math.round(safe * 10 ** precision) / 10 ** precision;
  const minutes = Math.floor(rounded / 60);
  const remainder = rounded - minutes * 60;
  const secondText = precision > 0
    ? remainder.toFixed(precision).padStart(precision + 3, "0")
    : Math.round(remainder).toString().padStart(2, "0");
  return `${minutes}:${secondText}`;
}
