# UI/UX improvement pass

## Product contract and direction

This is an improvement of the existing editor, not a rebuild. Creators choose a Surah and ayah range, audition recitation, select or import backgrounds, arrange clips, style the text, and render/download a video. A selection owns its reciter/timing; background clips own source and trim; recommendations are suggestions until explicitly added. All these capabilities, local saving/undo, manual text controls, quality presets, cancellation and render recovery must survive.

Keep the dark media workspace, parchment text, gold action color, and distinct Arabic typography. Use the existing 4px spacing rhythm, 6/8px control/card radii, 12px supporting text, 13/14px controls and 16px section titles. Enlarge working space for visual decisions; separate media from captions and actions. Reference classes from the installed real-ui knowledge: media libraries separate asset inspection from committing it; temporal editors expose selection and direct manipulation; bilingual reference indexes support retrieval by name and number. Adapt these principles to Quran selection and recitation-length clips. Reject decorative dashboard cards and marketing treatments.

## Prioritized plan (before implementation)

1. **Surah retrieval:** replace the 114-item-only select with a keyboard accessible bilingual search selector; normalize Arabic marks, Latin punctuation, and Arabic/English numerals. Selection continues through the existing onSurah callback.
2. **Background discovery:** distinguish Recommended / Library / Browse / Upload. Give recommended videos large, unobscured stills and explicit inline play/pause. Handle failed/missing posters with decoded video frames. Put names, duration, source and actions outside the media. Preserve recommendation settings/results across source tabs. Clearly distinguish append from replace.
3. **Workspace:** increase desktop inspector space, simplify readiness chrome, keep mobile preview and generation reachable, and clarify export settings. Preserve the simultaneous desktop preview/editor relationship.
4. **Timeline and Preview:** expose reorder/delete commands for touch users, duration/coverage information, and accessible add-menu dismissal. Add direct preview seeking/fullscreen using existing synchronization callbacks.
5. **Text and shared controls:** group long text controls by what they affect and allow precise numeric entry next to sliders. Keep every value/range and manual control.
6. **Validate and fix:** automated search/control regressions; real recommended media and preview playback; library selection, timeline operations and undo; responsive screenshots at phone/tablet/desktop; real render smoke test. Review scope, Arabic, keyboard/focus, state handling and visual obstruction.

## Initial evidence

Source and rendered inspection: recommendations occupied most of the inspector before any asset appeared; recommended images were only 72px wide; the local library was called Recommended Set; library actions and titles overlaid the image. Timeline reorder/delete relied on keyboard/drag, preventing an obvious touch workflow. Typography was a long undifferentiated scroll and sliders lacked exact entry. Export lived under the vague Format & style label. Before screenshots are in temp/ui-pass/.

## Implemented and reviewed

- Searchable bilingual Surah combobox: Arabic marks/alef variants, English punctuation, Western/Arabic/Persian numerals, keyboard arrows/Enter/Escape, empty results. Choosing the current Surah preserves the ayah range.
- Separate Recommended, Library, Browse and Upload surfaces; sticky source navigation; optional recommendation refinements collapsed; results retained across source tabs. Large uncropped media areas, separate captions/actions, muted inline preview, one preview playing at a time, and decoded-frame fallback for failed posters. Interrupted playback does not falsely report a broken source.
- Explicit append/replace actions; accurate partial-set clip counts; stale recommendation responses ignored; failed adds reported; repeat manual searches work. A downloaded recommendation was actually appended to the existing two-clip timeline. Large local libraries now support name search and media-type filtering. Adjustments and measured source dimensions are accessible above the asset list.
- Wider desktop inspector, simpler readiness area, explicit Format & export label, mobile generation action, centered Studio stage, direct seek bar and fullscreen Preview. Existing audio/timeline callbacks still drive seeking and ayah changes.
- Grouped text-card, Arabic, translation and header controls; exact number entry, bounds/step handling and Escape recovery next to existing sliders. Ayah marker control lives with Arabic controls. No values, ranges, layout defaults, reciters or font/render systems removed.
- Visible Timeline move-earlier/move-later/remove actions, sequence/audio duration summary, selected-clip label padding and add-menu Escape/outside dismissal. Drag, trimming, keyboard operations and Undo remain.
- Download actions moved above the result player; “Back to editor” accurately describes retaining the current settings. Fixed a runtime-observed black first-frame canvas: the native decoded MP4 frame was valid while both player bitmaps stayed black until playback. Presentation callbacks plus a post-paint refresh now populate the paused player before Play; source changes cancel pending presentation work.

## Validation and finish gate

- **PASS — build/regressions:** production TypeScript/Vite build; 36 frontend tests and 27 backend tests. New tests cover multilingual/numeral search, selection preservation, exact controls, poster failure, offscreen/aborted playback, stale recommendation requests and first-frame presentation.
- **PASS — real media/workflow:** actual recommended-video search, inline playback and pause-on-another-preview, tab-state persistence, real stock download/add, library filtering/empty results, Timeline append/reorder/remove/Undo/Fit, Preview playback/seeking/fullscreen, result playback and first-frame presentation. Seeking to 8.55s selected Al-Fajr 89:7 in the tested 89:6–8 range.
- **PASS — real exports:** Alafasy 89:7, 4.4s / 2,578,385 bytes; Alafasy 89:6–8, 17.11s / 10,050,580 bytes. Both real UI jobs produced FHD 1080×1920 MP4 and Light copies. Main files: `output/al-fajr-89-7-7-alafasy-20260908-123154-54e8bf4a2ca1.mp4` and `output/al-fajr-89-6-8-alafasy-20260908-123539-ea22cb1a0e67.mp4`. Extracted and inspected a real first frame with correct Quran text/marker.
- **PASS — responsive/visual review:** desktop 1440×1000, tablet 820×1180, phone 390×844 and narrow 320×740; Arabic search with diacritics/numerals, keyboard focus, large recommendation images, empty library filter and fullscreen. No page-level horizontal overflow in the measured phone state. Screenshots retained under `temp/ui-pass/`, including `final-desktop.png`, `final-mobile-recommended.png`, `narrow-surah-search.png`, `library-search.png`, `final-mobile-timeline.png` and `result-first-frame-fixed.png`.
- **PASS — scope/capability/craft:** Quran/QCF/marker, reciter versions, translation, audio timing, source acquisition, synchronization, manual controls, save/undo, render/export/quality and recovery paths preserved. Renderer/backend production code unchanged in this UI pass. Existing brand tokens and reduced-motion policy retained; imagery serves asset inspection, with controls outside its bounds.
- **Limits:** viewport emulation and desktop Chrome testing, not physical-device or assistive-technology certification. Provider playback can still fail externally; a still/retry state remains available. No social publishing or unrelated product capabilities added.
