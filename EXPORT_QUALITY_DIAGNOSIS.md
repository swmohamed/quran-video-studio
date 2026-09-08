# End-to-end video quality — 8 September 2026

This pass fixes live display scaling, stock-source selection/cache behavior, and social-upload encoding. It preserves Quran text, QCF shaping and the ayah glyph, font sizes, layout, reciters, audio assembly and synchronization.

## Verified issues and fixes

| Quality stage | Finding | Implemented fix |
| --- | --- | --- |
| In-app playback | At 360 × 640 / DPR 1, Chrome's native video surface reproduced nearest-neighbor downscaling exactly, fragmenting thin strokes. Drawing a video directly into a small canvas also reproduced it. | Both exported-video playback and Studio video backgrounds now copy the decoded frame at native resolution, then resize that bitmap once with high-quality smoothing. This runs live, not only in the frame inspector. |
| Display geometry | A canvas sized from layout dimensions ignores the Studio's ancestor transform; including the player border also causes a final unnecessary resize. | Backing dimensions use transformed, border-free content bounds × device pixel ratio. Paused seeks, framing changes, resize, source changes, fullscreen, and DPR changes repaint. |
| Source acquisition | Rendition selection favored the smallest FHD file; downloading the same provider ID again returned an older cached file even when a better rendition was selected. | Select the highest native rendition within the known 200 MB limit. Cache by asset and rendition URL, preserving referenced files. Unique temporary files and exclusive publication handle concurrent imports. |
| Source truthfulness | Provider original dimensions could describe a lower-resolution downloaded derivative. | Prefer originals/full-HD derivatives when actually available and report measured local dimensions. The library explains when the selected crop enlarges a source. |
| Background adjustment | Export mapped CSS blur to half the specified Gaussian sigma. | Correct Gaussian interpretation and resolution-aware blur scaling; background filters remain before text. |
| Delivery compression | Standard CRF 18 introduced measurable additional text error; there was no dedicated social master. | Added Social: CRF 16 / slow with a two-second maximum GOP and four reference frames. New projects default to Social; explicit saved settings remain unchanged. |
| Decoder compatibility | Slow's default five references signaled unnecessary H.264 Level 5.0 for the social FHD test. | Social caps references at four; the real FHD master signals High@L4.0. |

No extra sharpening, larger font, low-resolution text layer, or H.264 intermediate was introduced. FHD/UHD text stays native-resolution lossless RGBA. Light retains its premultiplied-alpha high-quality downsample. Multi-background intermediates remain lossless FFV1/full-chroma. H.264 receives its BT.709 limited-range 4:2:0 conversion after composition. Direct ProRes HQ/4444 paths were checked for an accidental H.264 or yuv420 intermediate; none was found.

## Social upload master

- 1080 × 1920, progressive 30 fps, H.264 High@L4.0, square pixels.
- CRF 16, slow preset, AQ3, deblock -1/-1, four references, GOP up to 60 frames / keyint_min 30.
- Limited-range BT.709, yuv420p, AAC stereo 44.1 kHz at 256 kb/s, MP4 faststart; inherited source metadata stripped.
- Full output resolution is preserved. UHD remains available; Light is a smaller sharing copy and is not the recommended upload file.
- Prepared real Alafasy recitation, Al-Fajr 89:6–8: **17.11 seconds, 10.93 MB, 5.11 Mb/s total**. Video averages 4.85 Mb/s; CRF allocates bitrate to image complexity rather than padding static frames to an arbitrary fixed rate.
- Master: `output/al-fajr-89-6-8-alafasy-20260908-111516-16a6963ed1f5.mp4`.

The format follows the compatible MP4/H.264/SDR approach described in [TikTok's media guide](https://developers.tiktok.com/docs/en/content-posting-api-media-transfer-guide) and [YouTube's upload guidance](https://support.google.com/youtube/answer/1722171?hl=en). CRF/GOP choices are application quality decisions verified on these exports, not claims about a platform's private transcoder. Blur semantics were checked against [W3C Filter Effects](https://www.w3.org/TR/filter-effects-1/#funcdef-filter-blur) and [FFmpeg gblur](https://ffmpeg.org/ffmpeg-filters.html#gblur).

## Real measurements and comparisons

- Same frame: actual React Studio Preview with loaded QCF font → pre-YUV composition → extracted final MP4 → live small player → fullscreen. Compared at equal display sizes and outside text fade intervals.
- `temp/export-quality/complete-chain-comparison.png` shows all four raster/display stages at 360 pixels wide. `complete-small-comparison.png` repeats this at unchanged manual **36 px Arabic / 20 px translation**.
- In the measured text region, error relative to a Lanczos fit of the native browser frame fell from **15.41 to 6.90 RGB RMSE** with live playback scaling. Different high-quality filter kernels can still differ; this is a same-frame comparison, not a universal perceptual score.
- For identical sources, H.264-only text PSNR improved **39.81 → 41.17 dB** on a still and **39.69 → 41.95 dB** on motion with Social versus Standard.
- A clearly labeled **local recompression stress test**, not a platform upload, re-encoded both masters identically to 720 × 1280 / CRF 26 fast. Social remained slightly closer to the same pre-YUV reference: still **32.730 → 32.889 dB**, motion **32.688 → 32.746 dB**. The aggressive second encode dominated the remaining loss.
- Imported and rendered the actual original of Pexels 210186: **2200 × 1331**, compared with the prior cached **1600 × 968**. Both files are retained. This landscape image still needs enlargement for a vertical FHD crop; its original does not contain native vertical 4K detail.
- Real blur-12 exports use Gaussian sigma 12 at FHD, 24 at UHD, and 6 for Light. At equal 360-pixel display width, background-only pre-encode comparisons against FHD measured **59.73 dB PSNR for UHD** and **55.39 dB for Light**, confirming consistent apparent blur without changing text.
- Generated real FHD still/motion, multiple-ayah upload master, small-font, UHD, timeline and ProRes validation outputs. Request bodies, exact FFmpeg arguments, lossless layers, extracted first/one-second frames, and measurements are retained under `temp/export-quality/`.

## Application validation

- Desktop 1440 × 1000, mobile 390 × 844, tablet 820 × 1180, plus exact 360 × 640 comparisons; DPR 1 and 2, inline and fullscreen.
- Play/pause, seek, end, mute/volume, fullscreen enter/exit, source replacement, frame inspection, Escape and focus restoration. Native fallback is retained in code; physical Safari/OS fullscreen was not tested.
- FHD moving master: **0 dropped / 513 video frames** on this desktop browser. Two retained canvas copies per frame; measured JS draw-call submission averaged 0.22 ms (not a GPU completion benchmark). UHD check: **2 dropped / 132 frames**. This is not physical-phone performance certification.
- Canvas objects are reused; decoded-frame callbacks avoid repainting unchanged frames. Offscreen/hidden surfaces stop canvas work without altering recitation timing. Native OS fullscreen on browsers requiring it uses that OS player's scaler.
- Production build passes; **27 backend tests and 19 frontend tests pass**.

## Reproduction and limits

Run `backend/.venv/Scripts/python.exe tests/diagnose_export_quality.py` from `backend` for the base pixel audit. Complete-pass requests/results are in `temp/export-quality/complete-social-*/`. Recompression inputs, exact commands, masks, frames, outputs and `run_stress.py` are in `temp/export-quality/recompression-proxy/`.

No authenticated TikTok/Reels/Shorts upload was performed. The provided master is ready for upload. Platform processing, adaptive delivery resolution, viewer data-saving settings, third-party/OS player scaling, display pixel count, and detail absent from an original source remain outside the app's control. Skia Preview text and FreeType export text have small rasterization/hinting differences; neither is enlarged or artificially sharpened to hide them.
