# Egyptian Arabic Short Drama Pipeline — $0, no card, no paid API

Makes one vertical short drama episode (1080×1920, 45–60 s, Egyptian Arabic voice, burned-in RTL Arabic captions, slow zoom/pan on every image, soft music bed, a low hit at the twist) using only free tools:

| Part | Tool | Key / card needed |
|---|---|---|
| Story | Story bank in `stories/episodes.json`, or a free Groq model if `GROQ_API_KEY` is set | none (Groq key is optional) |
| Images | Pollinations.ai (`image.pollinations.ai`) | none |
| Voice | `edge-tts`, voices `ar-EG-SalmaNeural` / `ar-EG-ShakirNeural` | none |
| Music | Synthesised inside ffmpeg (A-minor pad + twist hit) | none, no licence |
| Captions | ASS subtitles rendered by ffmpeg/libass with bundled font Tajawal (OFL) | none |
| Assembly | ffmpeg (`zoompan`, `ass`, `concat`, `loudnorm`) | none |
| Daily run | GitHub Actions cron (free minutes on public repos) | GitHub account only |

Repo: https://github.com/youssefwael19-cmd/short-drama-egypt

Sample episode «سنة الميلاد» — 6 scenes, 59.7 s, 1080×1920, script in `stories/episodes.json`, metadata in `episodes/001-senet-el-milad.json`.

**Watch it on a phone:** https://pomf2.lain.la/f/dlz07b7v.mp4 (MP4, plays inline in Chrome mobile)

The sample MP4 is not committed to this repo yet (the build session could only push text files). The daily Action commits every new `episodes/<id>.mp4` to this repo with its own token, so `https://raw.githubusercontent.com/youssefwael19-cmd/short-drama-egypt/main/episodes/<id>.mp4` will work for future episodes after the first scheduled run.

## Run it

```bash
# needs: python3.10+, ffmpeg (static build is fine), pip install -r requirements.txt
python pipeline/make_episode.py --story 001-senet-el-milad
# daily mode: uses Groq if GROQ_API_KEY exists, else rotates the story bank by day
python pipeline/make_episode.py --story auto
```

Output: `episodes/<id>.mp4` + `episodes/<id>.json` (title, duration, YouTube text).

Options: `--story <id|auto>`, `--out-dir`, `--work-dir`, `--fresh-images`, `--fresh-voice`,
`--no-music`, `--no-twist-sound`, `--keep-work`.

## Pipeline steps (`pipeline/`)

1. `story.py` — picks the story: an id from `stories/episodes.json`, or a new one written by Groq (validated: 5–7 scenes, 70–160 words, known speakers, hook first, twist last). Any Groq error falls back to the story bank, so a run never breaks.
2. `media.py` — downloads one Pollinations image per scene (waits and retries on its free rate limit; plain gradient only as a last resort), makes one edge-tts MP3/WAV per dialogue line, synthesises the music bed and the twist hit.
3. `assemble.py` — builds the ASS caption file (Tajawal bold, RTL, white for one character, warm amber for the other, outlines for phone readability), renders each scene with a slow zoom or pan, concatenates, mixes voices + music to −14 LUFS, burns captions, writes H.264/AAC MP4 with `+faststart`.
4. `make_episode.py` — runs the steps, keeps the cut between 45 and 60 s (extends the last shot if short, speeds voices 10 % if long), writes metadata.
5. `upload_youtube.py` — optional, off by default; uploads one MP4 to YouTube when `YOUTUBE_TOKEN_JSON` exists.

## Env vars

| Var | Needed? | Use |
|---|---|---|
| `GROQ_API_KEY` | optional | write a fresh story each day (free tier, no card). Without it the story bank is used. |
| `GROQ_MODEL` | optional | Groq model name (default `llama-3.3-70b-versatile`). |
| `YOUTUBE_TOKEN_JSON` | later, optional | authorised YouTube OAuth token JSON for `upload_youtube.py` / the commented workflow step. |
| `YT_PRIVACY` | later, optional | `public` (default), `unlisted` or `private`. |

## GitHub Actions (daily, no server)

`.github/workflows/daily.yml` runs every day at 06:00 UTC (08:00 Cairo) and on the manual **Run workflow** button:
checkout → install ffmpeg + `edge-tts` → `make_episode.py --story auto` → commit `episodes/` back to the repo → upload the MP4 as a workflow artifact.

- Add `GROQ_API_KEY` under repo **Settings → Secrets and variables → Actions** to get a new story daily. Leave it out to rotate the bank.
- Action minutes are free for public repos.

## What is free and what is not

- **Free forever, no account:** Pollinations images (anonymous limit: about **1 image per 45 s per network**, so 6 scenes take ~4–5 minutes; the script waits), edge-tts, ffmpeg, the bundled font, synthesised music.
- **Free with an account, no card:** GitHub repo + Actions, Groq free tier (optional story writer).
- **Free with a one-time Google sign-in (later, YouTube):** create a Google Cloud project (free, no billing needed), enable *YouTube Data API v3*, make an OAuth client of type *Desktop app* and consent once as the channel owner, then save the resulting token JSON as the secret `YOUTUBE_TOKEN_JSON`. One upload per day uses a tiny part of the free daily quota (an upload costs ~1600 of 10 000 units). The unverified-app limit is fine here because the only user is the channel owner. The workflow has this step commented out; it is **not** used for the sample.
- **Facebook (later):** needs a Facebook Page, a Meta developer app and Page access token via Graph API (`pages/video` / Reels Publishing API). That needs a Meta review for some permissions and can ask for business verification — still $0, but more setup than YouTube.
- **Daily cost:** **$0** (public GitHub repo = free Actions minutes; all media sources keyless; YouTube upload is free quota).
- **Not free / not used:** Pollinations paid API key (only removes the 45 s wait), paid TTS, stock footage, music licences, servers.

## Limits to know

- Anonymous Pollinations can be slow or return 503; the script retries up to 12 times, then uses a gradient card for that scene. Re-run with `--fresh-images` to retry bad images.
- The free Pollinations tier returns a small corner mark; every clip starts at zoom ≥ 1.15 and never shows the bottom 6 % of the image, so the mark stays outside the frame.
- AI images keep the scene style, not exact faces, between shots. Character descriptions are repeated in every prompt to reduce drift.
- edge-tts uses Microsoft's free read-aloud endpoint; no key, no account, but no uptime guarantee. It sometimes drops the connection; the script retries with a growing wait.
- The sample MP4 is hosted free on pomf2.lain.la (no account, serves `video/mp4` inline).
- The sample was made with the story bank; `GROQ_API_KEY` was not set.
