# Product improvement pass

## Scope and design contract

This is a targeted redesign and reliability pass on the existing local Quran video editor. The primary user selects a recitation, arranges background clips, adjusts text, previews synchronization, and exports a shareable video. The recitation remains the master clock. QCF page fonts, ayah markers, reciters, verified audio boundaries, translation, presets, and manual text controls must remain available.

Keep the preview, timeline, and settings relationship: creators need to see the composition while editing its controls. Preserve the restrained dark surfaces and warm accent. Improve control clarity, responsive access, status accuracy, and recovery before adding visual decoration. No new accounts, publishing features, or unrelated architecture.

## Priorities

1. **Export fidelity and timing:** inspect lossless text versus decoded output; fix demonstrated color, alpha, scale, sample-aspect or timeline-duration defects. Preserve visible typography size. Render real Quran selections at full delivery resolution.
2. **Operation reliability:** correct cancellation/progress, output naming, render polling/recovery, and undo behavior. Keep render completion and failure truthful.
3. **Timeline and preview:** improve direct manipulation, keyboard/touch parity, readable timing, playback errors, and compact-screen access.
4. **Background discovery:** improve duration/orientation/semantic ranking, request races, source-quality selection, and repeated metadata work where verified.
5. **Validation and release review:** frontend tests/build, backend regression tests, browser interactions at desktop/mobile, real exports and decoded frame inspection. Record limitations without claiming platform recompression was tested.

## Evidence and acceptance

- SOURCE-OBSERVED: background preparation pads clips after their trims; job progress restarts for optional outputs; editor polling marks any connection failure terminal; history mutates refs inside React state updaters; editor contains corrupted UTF-8 labels.
- RUNTIME-OBSERVED: baseline frontend build and 11 tests pass; default backend suite only collects 9 tests. Startup library request takes noticeably longer than other data calls.
- Success: completed videos retain correct dimensions/color/audio and timeline length; no false failure on a transient status request; undo and redo preserve each action; timeline and settings remain operable at compact sizes; search keeps relevant usable clips prominent.

## Ownership

- Astra: inspection, prioritization, job orchestration, editor integration, real rendering, validation and final review.
- Sol: critical pixel/color/alpha export audit and measured fixes.
- Terra: bounded timeline/preview UI and background-search implementation.

Working notes and validation results are recorded in `VALIDATION.md` at completion.
