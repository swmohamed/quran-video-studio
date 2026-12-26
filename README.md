# Quran Video Studio

A local web application for creating Quran recitation videos — Quranic Arabic
text with a traditional verse-end marker, translation, animated background,
and verse-synced recitation. Defaults to 9:16 for TikTok, Instagram Reels,
and YouTube Shorts. TikTok Landscape (16:9), YouTube landscape, portrait,
and square presets are also available.

Runs entirely on your machine. No accounts, no watermarks.

## Features

- **Verse-synced rendering** — the timeline is built from real measured audio
  durations (ffprobe), never from guessed timestamps.
- **Continuous full-surah audio mode** — one continuous recitation slice
  with verified verse boundaries and zero gaps between ayahs, for supported
  reciters. Falls back to verse-by-verse audio otherwise.
- **Background timeline** — clips sit under the video preview. Trim in/out
  points, reorder by drag or visible Move earlier / Move later controls, delete,
  and scrub a playhead. The preview jumps to the matching frame. Quran audio stays the master length:
  a shorter sequence loops, a longer one is cut at the recitation end.
- **Clip crossfade** — None or Crossfade (0.2–1.0s, default 0.5s). Preview
  and FFmpeg `xfade` use the same blend: the end of one trimmed clip into
  the start of the next. No black frames and no change to the audio track.
- **Background discovery** — get a coordinated Recommended set, preview every
  video before adding it, browse stock videos/photos from Pexels and Pixabay
  (your own API keys), upload media, and search/filter a growing local library.
  TikTok vertical recommendations favor calm portrait clips and clean room for
  Quran text instead of wide landscape searches.
- **Bilingual Surah search** — find a Surah by Arabic name, English name, or
  number. For example: `الفجر`, `Al-Fajr`, `89`, `٨٩` and `۸۹` all find Al-Fajr.
- **QCF page fonts in preview** — the live stage can show the same Quran.com
  QCF v2 ayah-end glyph used in the export, once that page font is cached.
- **Platform presets** — TikTok vertical, TikTok Landscape (1920×1080),
  Reels, Shorts, YouTube landscape, portrait, and square, with platform
  safe-zone overlays in the preview only.
- **Quality-first exports** — 1080×1920, 4K, or a light 540×960 copy; Small,
  Standard, Social and Best presets. Social produces an H.264 upload master
  tuned for TikTok, Reels and YouTube Shorts.
- **Sharp live playback** — the Studio and exported-video players use a
  retained native-resolution frame followed by one high-quality downsample,
  avoiding the coarse small-player scaling seen in some browsers.

## Quick start (Windows)

```
setup.bat    (first run: checks Python/Node/FFmpeg, installs dependencies, downloads Quran text)
start.bat    (launches backend + frontend, opens http://localhost:5173)
```

- App: http://localhost:5173
- Backend API: http://localhost:8000 (interactive docs at `/docs`)

### Stock background keys (optional)

To use the online background library, copy the example file and fill in your
free API keys:

```
copy data\stock_keys.example.json data\stock_keys.json
```

- Pexels: https://www.pexels.com/api/ (free)
- Pixabay: https://pixabay.com/api/docs/ (free)

`data/stock_keys.json` is local-only — your keys stay on this machine.

## Workflow

1. Search for a Surah by Arabic, English, or number, then pick an ayah range
   (up to 30 ayahs)
2. Choose a reciter and audio mode (continuous full-surah or verse-by-verse)
3. Choose a translation (or none)
4. Preview a recommended set or browse/upload a background. **Use background**
   replaces the sequence; **Add clip** appends to it.
5. Edit background order, trim and crossfade on the timeline under the preview.
6. Adjust text card, typography, and color; use the exact number field beside
   a slider for precise manual values. The preview updates live.
7. **Generate Video** — real per-stage progress, then play or download the MP4

On narrow screens, use **Preview / Timeline / Settings** to switch workspaces;
the mobile action bar keeps **Generate** reachable. The Preview includes direct
seeking and fullscreen. **Format & export** contains resolution, quality and presets. On short desktop
windows, **Show timeline / Hide timeline** gives the preview more room.
Render status reconnects after temporary network errors and survives a page
refresh while the backend is running; generated files remain in `output/`.

Use the full-resolution **Download MP4** with the **Social** preset for social
uploads. The optional Light copy trades detail for a smaller messaging file.
For 4K, choose UHD before
searching for new stock footage; source dimensions are shown in the results.
Already imported low-resolution footage cannot gain real detail by upscaling.

See [VALIDATION.md](VALIDATION.md) for the tested formats, quality checks and
remaining release checks.

## How rendering works (and why it is accurate)

- Verse audio is fetched per ayah (`SSSAAA.mp3`, e.g. `089006.mp3`) — or, in
  continuous mode, one full-surah recording is sliced at verified boundaries.
- Every ayah's audio is measured with **ffprobe**; the timeline is built from
  those real durations — timestamps are never guessed.
- Audio is concatenated with zero gaps; the recitation length defines the
  video length.
- Arabic text is shaped by a real HarfBuzz + FreeType pipeline (correct joining,
  ligatures, and diacritic positioning) and composited as transparent PNG cards.
- Backgrounds cover-crop (never stretch) to the target resolution. Several
  clips play in order, with an optional video crossfade at each join. The
  composed sequence loops if it is shorter than the recitation and is cut
  if it is longer. Brightness / contrast / saturation / blur / color
  overlays are FFmpeg filters. Original media files are never rewritten —
  only source, in-point, and out-point are stored.
- Composition remains lossless/full-chroma until final delivery conversion.
  Text and QCF layers are rasterized at the requested output resolution; the
  final BT.709 yuv420p conversion happens after composition.
- Output: H.264 + AAC, yuv420p, 30 fps, `+faststart`, verified with ffprobe
  (streams, resolution, codec, duration) before the result is returned. The
  Social preset uses CRF 16 / slow, AQ3, four references and a two-second GOP
  for a clean H.264 High@L4.0 social-upload master.

## Project structure

```
quran-video-studio/
├── frontend/          React + TypeScript + Vite + Tailwind (editor UI, live preview)
├── backend/           FastAPI app (api/, core/, services/, renderer/)
│   └── scripts/       fetch_quran_data.py (cache builder)
├── data/              surahs.json, verses/, translations, reciters, presets
├── audio/reciters/    verse-by-verse MP3 cache (downloaded on demand)
├── backgrounds/       bundled loops + thumbnails
├── fonts/             Amiri, Noto Naskh Arabic, Noto Sans Arabic, Inter
├── uploads/           user-uploaded backgrounds
├── temp/              per-job render scratch (cleaned automatically)
├── output/            generated MP4s
├── EXPORT_QUALITY_DIAGNOSIS.md  quality-pipeline findings and test evidence
├── UI_UX_IMPROVEMENTS.md        UI/UX findings and validation record
├── setup.bat / start.bat
```

## Data sources & attribution

- **Quran text (Uthmani):** Tanzil.net text served via api.alquran.cloud
  (`quran-uthmani` edition). Cached locally under `data/verses/`.
  The basmala prefix on first ayahs is stripped to match per-ayah audio.
- **Translation:** Saheeh International (via api.alquran.cloud, `en.sahih`).
- **Recitation audio:** everyayah.com verse-by-verse archives; full-surah
  recordings via QUL, QDC, QuranicAudio, and mp3quran where a reciter is
  verified. Current set includes Alafasy, Abdul Basit, Husary, Minshawi,
  Al-Muaiqly, Al-Dosari, Muhammad Ayyub, Al-Qatami, Al-Shuraim, and Ali
  Jaber. Downloaded on first use, then cached locally.
- **Stock media:** official Pexels / Pixabay APIs with user-provided keys.
- **Fonts:** Amiri (SIL OFL), Noto Naskh/Sans Arabic (SIL OFL), Inter (SIL OFL).

The data layer is replaceable: `backend/app/services/quran.py`,
`reciters.py`, and `surah_audio.py` are the only modules that know where
text/audio come from.

## Requirements

- Python 3.11+ (backend), Node.js 20+ (frontend build)
- FFmpeg + ffprobe on PATH (`winget install Gyan.FFmpeg`)
- Internet access for the first data/audio fetch; editing and cached ayahs work offline

## Troubleshooting

- **"FFmpeg was not found"** — install it (`winget install Gyan.FFmpeg`), reopen
  the terminal, restart with `start.bat`. The backend also honors `QVS_FFMPEG` /
  `QVS_FFPROBE` environment variables pointing at the executables.
- **Render fails at audio stage** — the reciter file for an ayah could not be
  downloaded; check internet access. Already-cached ayahs keep working.
- **Backend not reachable** — the backend window shows errors; it must stay open.

## Auto-post to TikTok (3 times a day)

`backend/autopost/` makes a new video on a schedule and posts it to your TikTok
through [Zernio](https://docs.zernio.com/platforms/tiktok) (`"poster": "zernio"`,
the default), whose TikTok app is already audited, so posts are public. Set
`"poster": "tiktok"` to post with your own app and TikTok's
[Content Posting API](https://developers.tiktok.com/docs/en/content-posting-api-get-started)
instead (private only until TikTok audits it; see *TikTok limits to know*).
Each run:

1. **Ayat** — `"selection": "popular"` (the default) picks from the well-known
   passages in `data/passages.json` (Ayat al-Kursi, the end of Al-Baqarah,
   Yasin, Ar-Rahman, Al-Mulk, Juz' Amma, verses on patience, mercy and dua…).
   Every passage is used once, in shuffled order, before any comes back, and
   none repeats within `minRepeatDays` (30). Some slots follow the day:
   Al-Kahf from Thursday evening to Friday afternoon, night verses (Al-Mulk, Al-Waqi'ah, the Mu'awwidhat…) in
   the late slot (22:00), fasting verses in Ramadan and Hajj verses on 1–13 Dhul
   Hijjah (Hijri dates computed offline; `hijriOffsetDays` corrects a one-day
   difference). Edit `data/passages.json` to add or remove passages; a line's
   optional `title` goes in the caption under the verse's opening words.
   **Clip length:** a passage longer than `clipMaxSeconds` (30) is cut at the
   whole ayah that ends closest to `clipTargetSeconds` (20); the next time that
   passage comes up it carries on from the ayah after the cut. A passage that is
   a whole surah, or a single long ayah like Ayat al-Kursi, is never cut. Set
   `"clipTargetSeconds": 0` to post whole passages as before.
   `"selection": "order"` instead takes the next ayat in order from `start`
   (up to `maxSeconds` of recitation / `maxAyahs`, never across a surah end).
   Progress is kept in `data/autopost_state.json`, so nothing repeats.
2. **Reciter** — one reciter per day, rotating through `reciters`
   (ids from `data/reciters.json`). All videos on one day use the same reciter.
3. **Background** — one stock clip per ayah, chosen by the existing ayah visual
   match from that ayah's translation wording (sea, sky, rain, mountains…).
   Unseen or sacred subjects and people are never searched; background audio is
   always dropped. Clips used recently are not reused. Needs Pexels and/or
   Pixabay keys (see *Stock background keys*); without them it falls back to
   `fallbackBackground`. Only clips that are already vertical and at least
   `minClipSize` (default 1080×1920) are used, so no wide clip is cropped and
   enlarged; an ayah with no such clip takes the best other clip. `style.blur`
   (default 2) softens the footage a little: fine detail like grass is what
   TikTok's compression smears most, and the verse text stays sharp. Set
   `"minClipSize": []` or `"blur": 0` to turn either off.
   The first ayah's text is on screen from the very first frame, and
   `"trimLeadSilence": true` (the default) cuts any quiet before the reciter's
   first word, so the voice starts with it. Set it to `false` to keep the
   recording's head as is.
   **The look in use** is the `experiment` variant in `.github/autopost.json`
   (its `config` overrides the settings here). `look-2` / `words` does this:
   - `"phraseText": true` shows each ayah a few words at a time, in step with the
     reciter, from the recording's own word timestamps (Quran Foundation / QUL).
     Text is cut at the mushaf's pause signs first and never inside a phrase like
     لا إله إلا هو. Nothing is guessed: reciters without word timestamps (ayyub,
     qatami, shuraim, jaber, banna), or an ayah whose timestamps don't match its
     words, keep the whole ayah on screen. Such a video is recorded as
     `words-whole` (or `words-tall-whole`), so the stats compare it apart. Needs `"translation": "none"`.
   - `"background": "night"` uses one calm night clip from `nightQueries` for the
     whole video. Titles with people, cars, neon, Christmas and the like are left
     out, and 4K comes first. `"clipCandidates": 3` downloads three, measures how sharp,
     clean and dark each is, keeps the best, and skips a fade from black at its start.
   - `introBlackMs` / `introFadeMs` are 0: picture and verse from the first frame.
     The cover sent to TikTok is a moment with the first words on screen.
   - `style.glow` is a soft shadow in place of the outline; `style.arabicWeight` (400-700).

   Posts take turns between `words-tall` (vertical, full screen) and `words` (wide),
   and both posts of a turn search the same `nightQueries` entry. The vertical text
   sits above TikTok's caption and inside its buttons (`style.textWidthPct`). It uses
   only clips that are vertical already and at least 1080x1920; when none is good
   enough, that post uses its `"fallback"` variant and is recorded as `words`.
4. **Approval or auto** — `"mode": "approval"` sends the video to your Telegram
   with the surah, ayat and reciter plus **Post / Skip** buttons, and posts only
   after you press Post. `"mode": "auto"` (the setting in `.github/autopost.json`)
   posts straight away and sends you a Telegram note with the video's TikTok
   link (it waits up to `"zernio": {"linkWaitMinutes": 10}` for TikTok to make
   the link; if it isn't ready by then the note says the video is still
   processing), or the error if it failed (a failed video is posted again by the next run). A video
   that was waiting for approval when you switch to auto is posted by the next
   run, unless you pressed Skip on it. Either way the TikTok caption names the
   surah, ayat and reciter (`caption` template). In the template, `{opening}` is
   the verse's own first words (the first ayah, cut at a pause sign within
   `openingMaxWords`, 12), and `{comment}` is one line from `commentPrompts`
   (e.g. "اكتب في التعليقات: سبحان الله"), a different one each post. `{about}` is
   the passage's title with the surah and ayah numbers, and `{surahTag}` /
   `{reciterTag}` are hashtag forms (`سورة_الفرقان`).

### Setup

1. **TikTok developer app** — at [developers.tiktok.com](https://developers.tiktok.com/)
   create an app, add **Login Kit** and **Content Posting API** (turn on
   *Direct Post*), add the **Desktop** platform with redirect URI
   `http://localhost:8765/callback/`, and request the scopes
   `user.info.basic`, `video.publish`, `video.upload`, plus `user.info.stats`
   and `video.list` (Display API) for the daily stats below.
2. **Secrets** — `copy autopost.env.example.bat autopost.env.bat` and fill in
   `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`. For approval mode, create a bot
   with [@BotFather](https://t.me/BotFather) for `TELEGRAM_BOT_TOKEN`, send the
   bot one message, and put your chat id (from
   `https://api.telegram.org/bot<TOKEN>/getUpdates`) in `TELEGRAM_CHAT_ID`.
   `autopost.env.bat` is git-ignored.
3. **Config** — `copy data\autopost.example.json data\autopost.json` and edit
   (selection, reciters, mode, privacy, caption).
4. **Log in once** — `autopost.bat login` opens TikTok in the browser. The token
   is saved to `data/tiktok_token.json` (git-ignored) and refreshed
   automatically; log in again only if it has not run for ~180 days.
5. **Try it** — `autopost.bat run --dry-run` renders the next video without
   posting (check `output/`), then `autopost.bat run` for a real run.
6. **Schedule on your PC (optional)** — `powershell -ExecutionPolicy Bypass -File schedule_autopost.ps1`
   registers the `QuranAutoPost` task every 4 hours. The PC must be on and
   signed in. Logs: `output/autopost.log`.

### Run it on GitHub Actions (PC can stay off)

`.github/workflows/autopost.yml` runs the same thing 3 times a day on GitHub's
servers, at 06:07, 19:07 and 22:07 Cairo time. GitHub never started this repo's
scheduled runs, so the times live on [cron-job.org](https://cron-job.org): one
job with time zone Africa/Cairo sends `POST
https://api.github.com/repos/<owner>/<repo>/actions/workflows/autopost.yml/dispatches`
with body `{"ref":"main"}` and headers `Accept: application/vnd.github+json` and
`Authorization: Bearer <token>`, where the token is a fine-grained token for
this repo only with **Actions: Read and write**. GitHub answers 204 when the run
starts. The token stays on cron-job.org and expires on the date you picked;
make a new one before then. The workflow only runs from main.
Settings live in `.github/autopost.json`; the reciter switches at Cairo midnight.

In approval mode, after a run sends a video to Telegram it keeps listening for
`approvalWaitMinutes` (20 in `.github/autopost.json`). Press **Post** or
**Skip** in that time and it acts at once: the buttons go away and the bot
replies. A later press is picked up by the next run, which first checks
Telegram for your answer on the previous video (**Post** → it is published
now; **Skip** → dropped), then makes the next video and sends it to you (the
longest gap is 06:00 → 19:00).
Use **Actions → Quran auto-post → Run workflow** to run it sooner. If the
Telegram message of a waiting video was deleted, tick **Skip the video waiting
for your Telegram answer** in that form: the run drops it and makes a new one.
Tick **Post the video waiting for your Telegram answer now** instead to publish
it without a press. A Post press is saved with the video, so if publishing
fails the next run tries again by itself; tick Skip to drop it instead.

**Zernio:** make an account on zernio.com, connect TikTok there, create an API
key and save it as the repository secret `ZERNIO_API_KEY`. The run finds your
only connected TikTok account by itself; if you connect more than one, set
`"zernio": {"username": "..."}` to the one these videos go to (or, with no
username set, add a Variable `ZERNIO_TIKTOK_ACCOUNT_ID`). A named account that
isn't connected fails with a message; the video never goes to another one.
Connecting TikTok lets Zernio post to that account.

**A second TikTok account:** connect it on zernio.com too, and put its username in
`"secondUsername"` in `.github/autopost.json`. Every run then
makes a second video for it after the main one, with the same look but another
passage and other clips. It keeps its own state (`autopost_state-second.json`):
a failed post on one account neither stops nor repeats the other's, and the
second account counts in neither the A/B test nor `data/stats.json`. Telegram
notes name the account. It needs `"mode": "auto"` and `"poster": "zernio"`.
Set `"secondUsername": ""` to turn it off.

1. Create the TikTok app (step 1 of *Setup*). Nothing needs to be installed on your PC.
2. In the repo: **Settings → Secrets and variables → Actions → New repository
   secret**, add:

   | Secret | Value |
   |---|---|
   | `TIKTOK_CLIENT_SECRET` | from your TikTok app |
   | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | your bot and chat id |
   | `PEXELS_API_KEY` and/or `PIXABAY_API_KEY` | stock background keys |
   | `AUTOPOST_STATE_KEY` | any long random password (encrypts the saved TikTok token) |
   | `SECRETS_TOKEN` | recommended: keeps the TikTok login safe in a secret (see *Keep the TikTok login* below) |
   | `TIKTOK_REFRESH_TOKEN` | filled in by the runs once `SECRETS_TOKEN` is set; or by hand if you logged in on your PC with `autopost.bat login` + `autopost.bat token` |

   Then open the **Variables** tab next to Secrets and add `TIKTOK_CLIENT_KEY`
   (your app's client key) there. It must not be a secret: GitHub hides secret
   values in logs, which would turn the login link into `client_key=***`. The
   client key is public anyway; it is part of every TikTok login link.

3. Merge to the default branch. The **Run workflow** button and the dispatch
   call only work for workflows on the default branch.
4. **Log in to TikTok from GitHub** — Actions → **TikTok login** → Run workflow:
   - Leave the box empty and run. Open the run's log, open the TikTok link it
     prints, and approve. The browser then shows a "can't reach localhost" page;
     that is expected. Copy that page's whole address.
   - Run **TikTok login** again and paste the address in the box. The token is
     saved encrypted for the auto-post runs. The code works once and only for a
     few minutes, so do this step right away.
5. Actions → **Quran auto-post** → Run workflow to test. The first video arrives
   on Telegram.

Between runs, the next-ayat position, the pending video and the TikTok token
are kept in an Actions cache (the token encrypted with `AUTOPOST_STATE_KEY`).
That cache can be lost: a run from another branch or a run that had no token
replaces it, and GitHub drops caches unused for 7 days.

**Keep the TikTok login.** TikTok rotates the refresh token on every use, so the
runs also write the newest one to the repository secret `TIKTOK_REFRESH_TOKEN`.
A lost cache then costs nothing: the next run logs in from that secret. The
token stays in GitHub's encrypted secrets and never goes into the repo or a log.
`GITHUB_TOKEN` can't write secrets, so this needs a token of your own, once:

1. GitHub → **Settings → Developer settings → Personal access tokens →
   Fine-grained tokens → Generate new token**.
2. Repository access: **Only select repositories** → this repo.
   Permissions → Repository permissions → **Secrets: Read and write**. Nothing else.
   Pick an expiry (up to a year) and note the date: when it expires the runs warn
   and the login goes back to the cache only.
3. Save it in this repo as the Actions secret `SECRETS_TOKEN`.
4. Run **TikTok login** once (both steps). Its log ends with "Saved the new TikTok
   login in the TIKTOK_REFRESH_TOKEN secret."

Without `SECRETS_TOKEN` everything works as before, and the runs print a warning
that the login is kept only in the cache.

Cost and limits: this repo is public, so standard GitHub-hosted runners are
free with no monthly minute cap. A run should take roughly 5–10 minutes
(installing FFmpeg and packages, downloading recitation and footage, encoding a
60-second 1080×1920 video); the job is capped at 60 minutes. On a private repo
that would be about 900–1,800 of the 2,000 free minutes a month, so use
`"quality": "high"` there. GitHub turns off scheduled workflows (here: TikTok
stats) in a public repo after 60 days without any commits; it emails you first,
and one click on **Enable workflow** turns it back on. Workflow logs in a public repo are public;
secrets are masked in them.

### Daily TikTok stats

`.github/workflows/tiktok-stats.yml` runs once a day (06:00 UTC: 08:00 Cairo in
winter, 09:00 in summer) and commits `data/stats.json`: followers, following,
total likes and video count from `user/info`, and views, likes, comments and
shares for up to 100 recent videos from `video/list`. It keeps one snapshot per
day for 30 days, and `latest.change` holds the change since the previous day.
It only reads from TikTok. If anything fails, the file's `error` field says
why and the last good numbers stay; posting is never affected.

It needs the scopes `user.info.stats` and `video.list`. After adding them to
the TikTok app, run the **TikTok login** workflow again (both steps) so the
saved token carries them. TikTok's `video/list` returns public videos, so
private (`SELF_ONLY`) posts may not show until the app is audited. Run it by
hand with **Actions → TikTok stats → Run workflow** (on `main`).

### TikTok limits to know

These apply to `"poster": "tiktok"` (your own TikTok app). The stats workflow
always uses your own app's token, whichever poster you pick.

- Until TikTok **audits** your app, API posts are private only: the account
  must be set to private and posts use `SELF_ONLY`. To post publicly, submit
  the app for audit in the developer portal, then set `"privacy":
  "PUBLIC_TO_EVERYONE"`. TikTok's guidelines say audited apps should serve
  creators posting their own content, and they review the posting flow.
- About 15 Direct Posts per account per 24 hours (3 per day here is fine).
- Alternative without Direct Post: `"tiktok": {"mode": "inbox"}` sends each
  video to your TikTok inbox as a draft that you finish in the app
  (scope `video.upload`, at most 5 pending drafts per 24 hours).

### Background license

Pexels ([license](https://www.pexels.com/license/)) and Pixabay
([license](https://pixabay.com/service/license-summary/)) footage is free to use,
including commercially, with no attribution required (credit is appreciated;
add `{credits}` to `caption` to name the sources).
