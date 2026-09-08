import { useEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type PointerEvent as ReactPointerEvent } from "react";
import type { BackgroundClip, BackgroundEntry, BackgroundSettings } from "../../types";
import { clampTrim, clipSequenceOffset, clipUsedDuration, DEFAULT_XFADE_S, ensureClips, makeClip, MIN_CLIP_S, sequenceDuration, sourceDuration } from "../../lib/bgTimeline";
import { clampPxPerSecond, clipEdges, effectiveFadeInfo, fitPxPerSecond, formatTimelineTime, parseTimelineTime, reorderInsertion, rulerTicks, snapTimelineTime, TIMELINE_DEFAULT_PX_PER_SECOND } from "../../lib/timelineMath";

const TRACK_HEIGHT = 88;
const STEP_S = 0.1;

export function BackgroundTimeline({ backgrounds, settings, onChange, audioDuration, playhead, onSeek, onOpenLibrary }: {
  backgrounds: BackgroundEntry[];
  settings: BackgroundSettings;
  onChange: (patch: Partial<BackgroundSettings>) => void;
  audioDuration: number | null;
  playhead: number;
  onSeek: (t: number) => void;
  onOpenLibrary?: () => void;
}) {
  const byId = useMemo(() => new Map(backgrounds.map((entry) => [entry.id, entry])), [backgrounds]);
  const clips = ensureClips(settings, backgrounds);
  const audio = audioDuration && audioDuration > 0 ? audioDuration : 0;
  const requestedFade = settings.transitionDuration ?? DEFAULT_XFADE_S;
  const sequence = sequenceDuration(clips, byId, settings.crossfade, requestedFade);
  const duration = Math.max(audio, sequence, 1);
  const fade = effectiveFadeInfo(clips, byId, settings.crossfade, requestedFade);
  const edges = useMemo(() => clipEdges(clips, byId, settings.crossfade, requestedFade), [clips, byId, settings.crossfade, requestedFade]);
  const [selectedId, setSelectedId] = useState<string | null>(clips[0]?.id ?? null);
  const [pxPerSecond, setPxPerSecond] = useState(TIMELINE_DEFAULT_PX_PER_SECOND);
  const [draftClips, setDraftClips] = useState<BackgroundClip[] | null>(null);
  const [drag, setDrag] = useState<{ from: number; insertion: number } | null>(null);
  const [announcement, setAnnouncement] = useState("");
  const [addOpen, setAddOpen] = useState(false);
  const [expanded, setExpanded] = useState(() => typeof window === "undefined" || !window.matchMedia("(min-width: 1024px) and (max-height: 760px)").matches);
  const viewportRef = useRef<HTMLDivElement>(null);
  const contentRef = useRef<HTMLDivElement>(null);
  const addRef = useRef<HTMLDivElement>(null);
  // State updates are asynchronous. Keep active pointer work in refs so a quick
  // drag/drop cannot accidentally use the insertion point from the prior render.
  const dragRef = useRef<{ from: number; insertion: number } | null>(null);
  const scrubPointerRef = useRef<number | null>(null);
  const touchSeekRef = useRef<{ id: number; x: number; y: number } | null>(null);
  const visibleClips = draftClips ?? clips;
  const selectedIndex = visibleClips.findIndex((clip) => clip.id === selectedId);
  const selected = selectedIndex >= 0 ? visibleClips[selectedIndex] : visibleClips[0] ?? null;
  const selectedEntry = selected ? byId.get(selected.sourceId) : undefined;
  const width = Math.max(duration * pxPerSecond, 320);
  const hasTransition = clips.length > 1;

  const commit = (next: BackgroundClip[], message: string) => {
    setDraftClips(null);
    onChange({ clips: next, id: next[0]?.sourceId ?? settings.id });
    setAnnouncement(message);
  };
  const seek = (time: number, fine = false) => {
    const bounded = Math.max(0, Math.min(audio || duration, time));
    onSeek(fine ? bounded : snapTimelineTime(bounded, [...edges, ...(audio ? [audio] : [])], pxPerSecond));
  };
  const moveSelected = (insertion: number) => {
    if (selectedIndex < 0) return;
    const next = reorderInsertion(clips, selectedIndex, insertion);
    commit(next, `Clip moved to position ${next.findIndex((clip) => clip.id === selected?.id) + 1}`);
  };
  const removeSelected = () => {
    if (!selected || clips.length <= 1) return;
    const next = clips.filter((clip) => clip.id !== selected.id);
    setSelectedId(next[Math.min(selectedIndex, next.length - 1)]?.id ?? null);
    commit(next, `Clip ${selectedIndex + 1} deleted`);
  };

  useEffect(() => {
    if (!clips.some((clip) => clip.id === selectedId)) setSelectedId(clips[0]?.id ?? null);
  }, [clips, selectedId]);
  useEffect(() => {
    if (!addOpen) return;
    const outside = (event: PointerEvent) => { if (!addRef.current?.contains(event.target as Node)) setAddOpen(false); };
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") { setAddOpen(false); addRef.current?.querySelector<HTMLButtonElement>("button")?.focus(); } };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("pointerdown", outside); document.removeEventListener("keydown", escape); };
  }, [addOpen]);
  useEffect(() => {
    const viewport = viewportRef.current;
    if (!viewport) return;
    const x = playhead * pxPerSecond;
    if (x < viewport.scrollLeft + 32 || x > viewport.scrollLeft + viewport.clientWidth - 32) {
      // This runs for every animation frame during preview playback. Instant
      // repositioning prevents a queue of smooth-scroll animations and keeps
      // the playhead truthful without making the editor feel laggy.
      viewport.scrollTo({ left: Math.max(0, x - viewport.clientWidth * 0.35), behavior: "auto" });
    }
  }, [playhead, pxPerSecond]);

  const onTimelineKeyDown = (event: ReactKeyboardEvent<HTMLElement>) => {
    if ((event.target as HTMLElement).matches("input,button,select,textarea")) return;
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") { event.preventDefault(); seek(playhead + (event.key === "ArrowLeft" ? -1 : 1) * (event.shiftKey ? 0.01 : STEP_S), event.altKey); }
    else if (event.key === "Home") { event.preventDefault(); onSeek(0); }
    else if (event.key === "End") { event.preventDefault(); onSeek(audio || duration); }
    else if (event.key === "Delete" || event.key === "Backspace") { event.preventDefault(); removeSelected(); }
    else if (event.altKey && (event.key === "PageUp" || event.key === "PageDown")) { event.preventDefault(); moveSelected(selectedIndex + (event.key === "PageUp" ? -1 : 2)); }
  };
  const timeAtPointer = (event: ReactPointerEvent) => {
    const rect = contentRef.current?.getBoundingClientRect();
    return rect ? (event.clientX - rect.left) / pxPerSecond : 0;
  };
  const fit = () => setPxPerSecond(fitPxPerSecond((viewportRef.current?.clientWidth ?? 320) - 2, duration));

  return <section className="qvs-tl-dock" aria-label="Background timeline" onKeyDown={onTimelineKeyDown}>
    <div className="qvs-tl-toolbar">
      <div><strong>Timeline</strong><output className="qvs-tl-time" aria-label="Current time">{formatTimelineTime(playhead, 3)}</output></div>
      <div className="qvs-tl-controls" role="group" aria-label="Timeline zoom">
        <button type="button" className="qvs-btn qvs-btn-ghost" onClick={() => setPxPerSecond((v) => clampPxPerSecond(v / 1.25))} aria-label="Zoom out">−</button>
        <span>{Math.round(pxPerSecond)} px/s</span>
        <button type="button" className="qvs-btn qvs-btn-ghost" onClick={() => setPxPerSecond((v) => clampPxPerSecond(v * 1.25))} aria-label="Zoom in">+</button>
        <button type="button" className="qvs-btn qvs-btn-ghost" onClick={fit}>Fit</button>
      </div>
      <label className="qvs-tl-transition"><input type="checkbox" checked={settings.crossfade} onChange={(e) => onChange({ crossfade: e.target.checked })}/> Crossfade
        {settings.crossfade && <><input type="range" min="0.2" max="1" step="0.1" value={requestedFade} disabled={!hasTransition} aria-label="Transition duration" onChange={(e) => onChange({ transitionDuration: Number(e.target.value) })}/><span>{hasTransition ? `${fade.effective.toFixed(2)}s effective` : "Add another clip to enable"}</span></>}
      </label>
      <button type="button" className="qvs-btn qvs-btn-ghost qvs-tl-collapse" aria-expanded={expanded} aria-controls="background-timeline-editor" onClick={() => setExpanded((value) => !value)}>{expanded ? "Hide timeline" : "Show timeline"}</button>
    </div>
    <div id="background-timeline-editor" className={`qvs-tl-body ${expanded ? "" : "is-collapsed"}`}>
    {fade.constrained && <p className="qvs-tl-warning" role="status">Requested {fade.requested.toFixed(2)}s fade is limited to {fade.effective.toFixed(2)}s by a short clip.</p>}
    <div className="qvs-tl-viewport scroll-thin" ref={viewportRef} tabIndex={0} role="region" aria-label="Scrollable clip timeline">
      <div className="qvs-tl-content" ref={contentRef} style={{ width }}
        onPointerDown={(event) => {
          if ((event.target as HTMLElement).closest("[data-clip]")) return;
          if (event.pointerType === "touch") {
            // Do not capture touch pointers: the scroll container must retain
            // native horizontal panning. A stationary tap still seeks on up.
            touchSeekRef.current = { id: event.pointerId, x: event.clientX, y: event.clientY };
            return;
          }
          scrubPointerRef.current = event.pointerId;
          event.currentTarget.setPointerCapture(event.pointerId);
          seek(timeAtPointer(event), event.altKey);
        }}
        onPointerMove={(event) => {
          if (scrubPointerRef.current === event.pointerId && event.currentTarget.hasPointerCapture(event.pointerId)) seek(timeAtPointer(event), event.altKey);
        }}
        onPointerUp={(event) => {
          const touch = touchSeekRef.current;
          if (touch?.id === event.pointerId) {
            touchSeekRef.current = null;
            if (Math.hypot(event.clientX - touch.x, event.clientY - touch.y) < 8) seek(timeAtPointer(event), event.altKey);
            return;
          }
          if (scrubPointerRef.current !== event.pointerId) return;
          scrubPointerRef.current = null;
          if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
        }}
        onPointerCancel={() => { scrubPointerRef.current = null; touchSeekRef.current = null; }}>
        <TimeRuler duration={duration} pxPerSecond={pxPerSecond}/>
        <div className="qvs-tl-track" style={{ height: TRACK_HEIGHT }}>
          {visibleClips.map((clip, index) => <Clip key={clip.id} clip={clip} index={index} entry={byId.get(clip.sourceId)} selected={clip.id === selected?.id} pxPerSecond={pxPerSecond}
            overlap={settings.crossfade && index < visibleClips.length - 1 ? fade.effective : 0}
            onSelect={() => { setSelectedId(clip.id); onSeek(clipSequenceOffset(visibleClips, index, byId, settings.crossfade, requestedFade)); }}
            onDelete={removeSelected}
            onTrimDraft={(patch) => setDraftClips(visibleClips.map((item) => item.id === clip.id ? { ...item, ...patch } : item))}
            onTrimCommit={(patch) => commit(clips.map((item) => item.id === clip.id ? { ...item, ...patch } : item), `Clip ${index + 1} trimmed`)} onTrimCancel={() => setDraftClips(null)} onKeyboardMove={(direction) => { const next = reorderInsertion(clips, index, index + (direction < 0 ? -1 : 2)); commit(next, `Clip moved to position ${next.findIndex((item) => item.id === clip.id) + 1}`); }}
            onDragStart={(event) => { event.currentTarget.setPointerCapture(event.pointerId); const next = { from: index, insertion: index }; dragRef.current = next; setDrag(next); setSelectedId(clip.id); }}
            onDragMove={(event) => { if (!event.currentTarget.hasPointerCapture(event.pointerId)) return; const rect = contentRef.current?.getBoundingClientRect(); if (!rect) return; const insertion = edges.findIndex((edge) => event.clientX - rect.left < edge * pxPerSecond); const next = { from: index, insertion: insertion < 0 ? clips.length : insertion }; dragRef.current = next; setDrag(next); }}
            onDragEnd={(cancelled) => { const activeDrag = dragRef.current; if (activeDrag && !cancelled) { const next = reorderInsertion(clips, activeDrag.from, activeDrag.insertion); commit(next, `Clip moved to position ${next.findIndex((item) => item.id === clip.id) + 1}`); } dragRef.current = null; setDrag(null); }} />)}
          {drag && <span className="qvs-tl-insertion" style={{ left: (edges[Math.min(drag.insertion, edges.length - 1)] ?? 0) * pxPerSecond }}/>}
          {audio > 0 && <span className="qvs-tl-audio-end" style={{ left: audio * pxPerSecond }} title="Audio end"/>}
          <span className="qvs-tl-playhead" style={{ left: Math.min(duration, playhead) * pxPerSecond }} aria-hidden="true"/>
        </div>
      </div>
    </div>
    {selected && selectedEntry && <TrimPanel clip={selected} entry={selectedEntry} onCommit={(patch) => commit(clips.map((item) => item.id === selected.id ? { ...item, ...patch } : item), `Clip ${selectedIndex + 1} trim updated`)}/>}
    <div className="qvs-tl-footer">
      <div className="relative" ref={addRef}><button type="button" className="qvs-btn qvs-btn-ghost" onClick={() => setAddOpen((v) => !v)} aria-expanded={addOpen}>+ Add clip</button>
        {addOpen && <div className="qvs-tl-add" role="group" aria-label="Add background clip">{backgrounds.map((entry) => <button type="button" key={entry.id} onClick={() => { const next = [...clips, makeClip(entry)]; setSelectedId(next.at(-1)?.id ?? null); commit(next, `${entry.name} added`); setAddOpen(false); }}>{entry.name}</button>)}{onOpenLibrary && <button type="button" onClick={() => { setAddOpen(false); onOpenLibrary(); }}>Browse backgrounds…</button>}</div>}
      </div>
      <div className="flex flex-wrap gap-1.5" role="group" aria-label="Selected clip actions">
        <button type="button" className="qvs-btn qvs-btn-ghost px-2" disabled={selectedIndex <= 0} onClick={() => moveSelected(selectedIndex - 1)}>Move earlier</button>
        <button type="button" className="qvs-btn qvs-btn-ghost px-2" disabled={selectedIndex < 0 || selectedIndex >= clips.length - 1} onClick={() => moveSelected(selectedIndex + 2)}>Move later</button>
        <button type="button" className="qvs-btn qvs-btn-ghost px-2" disabled={clips.length <= 1} onClick={removeSelected}>Remove clip</button>
      </div>
      <p className="text-[11px] text-ink-3">{clips.length} {clips.length === 1 ? "clip" : "clips"} · {formatTimelineTime(sequence)} background{audio ? ` · ${formatTimelineTime(audio)} recitation` : ""}{audio > sequence + 0.1 ? " · Background repeats to cover audio" : ""}</p>
    </div>
    <div className="sr-only" aria-live="polite">{announcement}</div>
    </div>
  </section>;
}

function TimeRuler({ duration, pxPerSecond }: { duration: number; pxPerSecond: number }) {
  return <div className="qvs-tl-ruler" aria-hidden="true">{rulerTicks(duration, pxPerSecond).map((time) => <span key={time} style={{ left: time * pxPerSecond }}><i/>{formatTimelineTime(time, time < 10 ? 1 : 0)}</span>)}</div>;
}

function Clip({ clip, index, entry, selected, pxPerSecond, overlap, onSelect, onDelete, onTrimDraft, onTrimCommit, onTrimCancel, onKeyboardMove, onDragStart, onDragMove, onDragEnd }: {
  clip: BackgroundClip; index: number; entry?: BackgroundEntry; selected: boolean; pxPerSecond: number; overlap: number;
  onSelect: () => void; onDelete: () => void; onTrimDraft: (patch: Partial<BackgroundClip>) => void; onTrimCommit: (patch: Partial<BackgroundClip>) => void; onTrimCancel: () => void; onKeyboardMove: (direction: -1 | 1) => void;
  onDragStart: (event: ReactPointerEvent<HTMLButtonElement>) => void; onDragMove: (event: ReactPointerEvent<HTMLButtonElement>) => void; onDragEnd: (cancelled: boolean) => void;
}) {
  const duration = clipUsedDuration(clip, entry);
  const source = sourceDuration(entry);
  const dragTrim = (edge: "in" | "out", event: ReactPointerEvent<HTMLButtonElement>) => {
    event.stopPropagation(); event.currentTarget.setPointerCapture(event.pointerId);
    const originX = event.clientX; const origin = edge === "in" ? clip.trimStart : clip.trimEnd; let finalPatch: Partial<BackgroundClip> = {};
    const move = (nextEvent: PointerEvent) => { const delta = (nextEvent.clientX - originX) / pxPerSecond; finalPatch = edge === "in" ? clampTrim(origin + delta, clip.trimEnd, source) : clampTrim(clip.trimStart, origin + delta, source); onTrimDraft(finalPatch); };
    const finish = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", finish); window.removeEventListener("pointercancel", cancel); onTrimCommit(finalPatch); };
    const cancel = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", finish); window.removeEventListener("pointercancel", cancel); onTrimCancel(); };
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", finish); window.addEventListener("pointercancel", cancel);
  };
  return <article data-clip className={`qvs-tl-clip ${selected ? "is-selected" : ""}`} style={{ width: duration * pxPerSecond, marginInlineEnd: -overlap * pxPerSecond }} tabIndex={0} aria-label={`Clip ${index + 1}: ${entry?.name ?? clip.sourceId}, ${formatTimelineTime(duration)}`} aria-current={selected ? "true" : undefined}
    onClick={onSelect} onFocus={() => !selected && onSelect()} onKeyDown={(event) => { if (event.altKey && (event.key === "ArrowLeft" || event.key === "ArrowRight")) { event.preventDefault(); onKeyboardMove(event.key === "ArrowLeft" ? -1 : 1); } else if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onSelect(); } else if ((event.key === "Delete" || event.key === "Backspace") && selected) { event.preventDefault(); onDelete(); } }}>
    {entry?.thumb ? <img src={entry.thumb} alt=""/> : <div className="qvs-tl-placeholder"/>}
    <span className="qvs-tl-clip-label"><b>{index + 1}</b> {entry?.name ?? clip.sourceId}<small>{formatTimelineTime(duration)}</small></span>
    <button type="button" className="qvs-tl-grip" aria-label={`Drag clip ${index + 1} to reorder`} onClick={(e) => e.stopPropagation()} onPointerDown={onDragStart} onPointerMove={onDragMove} onPointerUp={() => onDragEnd(false)} onPointerCancel={() => onDragEnd(true)}>⠿</button>
    {selected && <><button type="button" className="qvs-tl-handle is-in" aria-label="Trim In" onPointerDown={(e) => dragTrim("in", e)}/><button type="button" className="qvs-tl-handle is-out" aria-label="Trim Out" onPointerDown={(e) => dragTrim("out", e)}/></>}
    {overlap > 0 && <span className="qvs-tl-overlap" style={{ width: overlap * pxPerSecond }} title={`${overlap.toFixed(2)} second transition overlap`}/>}
  </article>;
}

function TrimPanel({ clip, entry, onCommit }: { clip: BackgroundClip; entry: BackgroundEntry; onCommit: (patch: Partial<BackgroundClip>) => void }) {
  const duration = sourceDuration(entry);
  const [draft, setDraft] = useState(() => clampTrim(clip.trimStart, clip.trimEnd, duration));
  const [inText, setInText] = useState(() => formatTimelineTime(clip.trimStart));
  const [outText, setOutText] = useState(() => formatTimelineTime(clip.trimEnd));
  useEffect(() => {
    setDraft(clampTrim(clip.trimStart, clip.trimEnd, duration));
    setInText(formatTimelineTime(clip.trimStart));
    setOutText(formatTimelineTime(clip.trimEnd));
  }, [clip.id, clip.trimStart, clip.trimEnd, duration]);
  const update = (edge: "in" | "out", value: number, commitNow = false) => { const next = edge === "in" ? clampTrim(value, draft.trimEnd, duration) : clampTrim(draft.trimStart, value, duration); setDraft(next); if (commitNow) onCommit(next); };
  const timeInput = (edge: "in" | "out") => {
    const raw = edge === "in" ? inText : outText;
    const setRaw = edge === "in" ? setInText : setOutText;
    const commitText = () => {
      const parsed = parseTimelineTime(raw);
      if (parsed == null) {
        setRaw(formatTimelineTime(edge === "in" ? draft.trimStart : draft.trimEnd));
        return;
      }
      const next = edge === "in" ? clampTrim(parsed, draft.trimEnd, duration) : clampTrim(draft.trimStart, parsed, duration);
      setDraft(next);
      setInText(formatTimelineTime(next.trimStart));
      setOutText(formatTimelineTime(next.trimEnd));
      onCommit(next);
    };
    return <input className="qvs-input qvs-tl-time-input" inputMode="decimal" aria-label={`${edge === "in" ? "In" : "Out"} time`} aria-describedby="qvs-tl-time-help" value={raw} onChange={(e) => setRaw(e.target.value)} onBlur={commitText} onKeyDown={(e) => { if (e.key === "Enter") { e.currentTarget.blur(); } }}/ >;
  };
  const updateRange = (edge: "in" | "out", value: number, commitNow = false) => {
    update(edge, value, commitNow);
    const next = edge === "in" ? clampTrim(value, draft.trimEnd, duration) : clampTrim(draft.trimStart, value, duration);
    setInText(formatTimelineTime(next.trimStart));
    setOutText(formatTimelineTime(next.trimEnd));
  };
  const commitRange = (edge: "in" | "out", value: number) => updateRange(edge, value, true);
  return <div className="qvs-tl-trim-panel"><div><strong>{entry.name}</strong><span>{formatTimelineTime(draft.trimEnd - draft.trimStart, 3)} used</span></div><div className="qvs-tl-trim-fields"><label>In {timeInput("in")}<input type="range" min={0} max={Math.max(0, draft.trimEnd - MIN_CLIP_S)} step={0.01} value={draft.trimStart} aria-label="In point" onChange={(e) => updateRange("in", Number(e.target.value))} onPointerUp={(e) => commitRange("in", Number(e.currentTarget.value))} onKeyUp={(e) => commitRange("in", Number(e.currentTarget.value))}/></label><label>Out {timeInput("out")}<input type="range" min={draft.trimStart + MIN_CLIP_S} max={duration} step={0.01} value={draft.trimEnd} aria-label="Out point" onChange={(e) => updateRange("out", Number(e.target.value))} onPointerUp={(e) => commitRange("out", Number(e.currentTarget.value))} onKeyUp={(e) => commitRange("out", Number(e.currentTarget.value))}/></label></div><span id="qvs-tl-time-help" className="sr-only">Use seconds or minutes and seconds, for example 1:02.25.</span></div>;
}
