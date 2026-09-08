# Improvement pass validation — 8 September 2026

The existing application was inspected and improved in place. There was no Git repository in this workspace, so no commit or PR was created.

## Improvements

- **Export fidelity:** supersampled transparent text is downscaled in premultiplied-alpha space. A real FFmpeg pixel test verifies that transparent black no longer darkens the antialiased ink edges. FHD/UHD remain native raster renders; font sizes and Quran shaping are unchanged.
- **Color and geometry:** background saturation uses the CSS RGB matrix, removing an implicit RGB/YUV round trip. Backgrounds normalize to square pixels, and delivery verification now checks square pixels and limited color range alongside the existing BT.709, H.264/AAC, resolution, frame-rate and duration checks. Stock GPS metadata and chapters are not inherited by exports.
- **Timeline fidelity:** padding no longer extends trimmed clips; each sequence has an explicit duration cap. Directly typed in/out points commit correctly. Touch seeking, drag ordering, fit, time formatting, and keyboard editing were improved. Clip widths retain the actual time scale even at low zoom.
- **Editor layout:** mobile preview fills the available space; Settings no longer sits below an empty pane. Format/style controls are collapsible, preserving space for content controls. Short desktop windows have a collapsible timeline, which remains accessible when resized to mobile. The completed-video player no longer clips a shrinking video container.
- **Recovery:** pure undo/redo works under React Strict Mode, including exact surah/range restoration. Render polling has one request in flight, reconnects after transient errors, and restores active/completed jobs after refresh. Storage failures are reported as session-only. Cancellation, optional-output progress, unique filenames, and duplicate download controls were corrected.
- **Search:** direct subject relevance precedes generic matches. Obsolete searches are aborted, retries are available, and the selected export resolution controls source rendition choice. UHD selects native UHD where offered; result cards show source dimensions. Original photo sources are retained. Background duration metadata is cached by file signature.

## Automated validation

- Frontend: **15 tests passed in 7 files**, including Strict Mode undo/redo, transient polling failure recovery, stopped-poll cleanup, settings migration, timeline math and UI primitives.
- TypeScript and Vite production build: **passed**.
- Collected backend suite: **18 tests passed**, including real FFmpeg alpha-edge and trimmed-sequence tests.
- Standalone suites: `test_stock_rank.py`, `test_bg_timeline.py`, `test_bg_crossfade_frames.py`, `test_reciter_versions.py`, and `test_ayah_visuals.py` **passed**. The ayah suite was run with Python UTF-8 mode because Windows redirected stdout otherwise failed to encode Arabic diagnostic text.
- A real three-clip crossfade measured **11.000 seconds**, matching its timeline. Before/mid/after frame luma checks confirmed blended joins and no black frames.

## Real Quran exports

`backend/tests/validate_release_renders.py` exercises the public render API with actual Alafasy recitation and Quran text. The final six-case run passed:

| Case | Dimensions | Duration | Additional coverage |
| --- | --- | --- | --- |
| TikTok, Al-Fajr 6–8 | 1080×1920 | 17.11 s | Trimmed, looping crossfade; Light and dual-track copies |
| YouTube, Al-Fajr 7 | 1920×1080 | 4.40 s | Landscape crop |
| Square, Al-Fajr 7 | 1080×1080 | 4.40 s | ProRes HQ master |
| Shorts, Al-Fajr 7 | 2160×3840 | 4.40 s | Native UHD text |
| Reels, Al-Fajr 7 | 1080×1920 | 4.40 s | Still-photo background |
| Portrait, Al-Fajr 7 | 1080×1350 | 4.40 s | Manual sizes/offsets and outline |

The harness verifies downloadable files, streams and geometry, monotonic progress, and decoded first/middle/end frames. The decoded vertical, Light and manual-control frames were visually inspected. The detailed request/output/probe report and frame PNGs are in `temp/release-validation/`; MP4/MOV results are in `output/`. An additional real LIGHT encode verified stripped GPS metadata and BT.709/SAR tags, and a ProRes smoke verified 10-bit video with PCM24 audio.

## Browser validation

- Real app used at **1264×625**, **390×844**, and **320×740**, including changing window size across the desktop/mobile boundary.
- Typed timeline in-point `0:01.25`, committed with Enter, verified its duration, and undid it successfully.
- Changed surah to Al-Ikhlaas, then undid it; the exact previous Al-Fajr range returned.
- Preview playback advanced through real ayahs using the cached continuous recording.
- Started a render through the UI, refreshed during rendering, recovered its status/result, refreshed the completed result, and played its MP4 in the browser.
- Started and canceled another render; the API remained `canceled` rather than changing to `failed`.
- Real Pexels ocean search returned videos; source-selection regression distinguishes FHD and UHD renditions.
- Final desktop and mobile-result axe scans: **zero automatic violations**. Gradient/media contrast and video captions still require manual accessibility assessment; this is not a full accessibility certification.
- Warm library enumeration measured approximately **0.59 s**, compared with **5.24 s** on its initial cache population for this library.

## Remaining release checks

- Actual TikTok/Reels/Shorts upload recompression and playback on physical iOS/Android devices were **not** tested. Local exports meet the tested H.264/AAC delivery contract; platforms control their later recompression.
- UHD cannot recover detail from already imported FHD/low-resolution media. New searches choose UHD when the provider supplies it.
- Job restoration works while the backend retains its in-memory job record. Durable job history/recovery across backend restarts and long-duration/concurrent-render stress testing remain worthwhile.
- The current application is a local tool. A public hosted service would separately require deployment hardening, resource limits, authentication and durable storage; no hosted deployment was attempted.
- Independent regression coverage for every reciter recording, the remaining AI-provider branches, and full assistive-technology testing remain future release work. Quran/QCF shaping, marker services, reciter registrations and audio-boundary systems were retained.

## Reproduce

From `frontend`: `npm test` and `npm run build`.

From `backend`: `.venv\Scripts\python.exe -m pytest -q` and `.venv\Scripts\python.exe -X utf8 tests/validate_release_renders.py`.

The real-render harness uses local media/caches and may fetch recitation data on first use. It writes new output files and takes longer than the unit suite.
