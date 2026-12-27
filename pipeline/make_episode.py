#!/usr/bin/env python3
"""Make one vertical Egyptian-Arabic short drama episode. 100% free tools.

Steps: story -> images (Pollinations) -> voice (edge-tts) -> timeline ->
moving clips + captions + music (ffmpeg) -> episodes/<id>.mp4

Run:  python pipeline/make_episode.py --story auto
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import assemble  # noqa: E402
import media  # noqa: E402
import story as story_mod  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FONTS_DIR = ROOT / "assets" / "fonts"
FPS = assemble.FPS

PAD_IN = 0.40      # silence before the first line of a scene
GAP = 0.30         # pause between two lines
TAIL = 0.70        # hold after the last line of a scene
MIN_SCENE = 1.4
TARGET_MIN, TARGET_MAX = 45.0, 60.0
TWIST_SCENE = 4    # 0-based scene index where the twist sound hits (5th scene)
MAX_LINE_CHARS = 27

# Free OFL font (Tajawal, Google Fonts). Fetched only if it is not on disk yet.
FONT_FILES = {
    "Tajawal-Bold.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/tajawal/Tajawal-Bold.ttf",
    "Tajawal-ExtraBold.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/tajawal/Tajawal-ExtraBold.ttf",
}


def log(msg: str) -> None:
    print(f"[episode] {msg}", flush=True)


def ensure_fonts() -> None:
    FONTS_DIR.mkdir(parents=True, exist_ok=True)
    for name, url in FONT_FILES.items():
        dest = FONTS_DIR / name
        if not dest.exists() or dest.stat().st_size < 10000:
            log(f"downloading font {name}")
            media.download_file(url, str(dest))


def line_paths(work: Path, si: int, li: int, voice: str, rate: str, text: str) -> tuple[Path, Path]:
    """Voice cache key includes text+voice+rate, so an edited line is re-voiced."""
    h = hashlib.sha1(f"{voice}|{rate}|{text}".encode("utf-8")).hexdigest()[:8]
    base = work / "voice" / f"s{si + 1:02d}_l{li + 1:02d}_{h}"
    base.parent.mkdir(parents=True, exist_ok=True)
    return base.with_suffix(".mp3"), base.with_suffix(".wav")


def synth_lines(story: dict, work: Path, speed_bonus: float, cached: bool) -> list[list[dict]]:
    chars = {c["name"]: c for c in story["characters"]}
    out: list[list[dict]] = []
    for si, sc in enumerate(story["scenes"]):
        scene_lines = []
        for li, ln in enumerate(sc["lines"]):
            c = chars[ln["who"]]
            base_rate = int(str(c.get("rate", "+0%")).replace("%", "").replace("+", "") or 0)
            rate = f"{base_rate + int(round(speed_bonus)):+d}%"
            mp3, wav = line_paths(work, si, li, c["voice"], rate, ln["text"])
            if not (cached and wav.exists() and wav.stat().st_size > 2000):
                dur = media.tts_line(ln["text"], c["voice"], rate, str(mp3), str(wav))
            else:
                dur = media.probe_duration(str(wav))
            scene_lines.append({"who": ln["who"], "text": ln["text"], "wav": str(wav), "dur": dur})
        out.append(scene_lines)
    return out


def build_timeline(story: dict, voiced: list[list[dict]], images: list[str],
                   pad_in: float = PAD_IN, gap: float = GAP, tail: float = TAIL,
                   extend_last: float = 0.0) -> tuple[list[dict], float]:
    t = 0.0
    scenes = []
    for si, lines in enumerate(voiced):
        start = t
        cur = start + pad_in
        timed = []
        for j, ln in enumerate(lines):
            if j > 0:
                cur += gap
            l_start = cur
            cur = l_start + ln["dur"]
            timed.append({**ln, "start": l_start, "end": cur})
        end = cur + tail
        if si == len(voiced) - 1:
            end += extend_last
        end = max(end, start + MIN_SCENE)
        scenes.append({"index": si, "image": images[si], "start": start, "end": end,
                       "lines": timed, "motion": assemble.MOTION_ORDER[si % len(assemble.MOTION_ORDER)]})
        t = end
    return scenes, t


def make_episode(story_arg: str, args) -> Path:
    t0 = time.time()
    story = story_mod.pick_story(story_arg)
    sid = story["id"]
    work = ROOT / args.work_dir / sid
    work.mkdir(parents=True, exist_ok=True)
    out_dir = ROOT / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    log(f"story: {sid} — {story.get('title_ar', '')} ({story.get('setting', '')})")

    # 1) images from Pollinations (free, no key). Waits on the free rate limit.
    images: list[str] = []
    for si, sc in enumerate(story["scenes"]):
        dest = str(work / f"scene_{si + 1:02d}.jpg")
        seed = int(story.get("seed", 1000)) + si * 17
        try:
            images.append(media.fetch_image(sc["image_prompt"], dest, seed=seed, fresh=args.fresh_images))
        except Exception as e:
            log(f"WARNING: image {si + 1} failed ({e}); using a plain gradient card")
            images.append(media.fallback_image(dest, seed))

    # 2) Egyptian Arabic voice, one wav per line
    log("synthesising voices with edge-tts...")
    cached = not args.fresh_voice
    voiced = synth_lines(story, work, 0.0, cached)

    # 3) timeline; keep the final cut between 45 and 60 seconds
    scenes, total = build_timeline(story, voiced, images)
    if total < TARGET_MIN:
        scenes, total = build_timeline(story, voiced, images, extend_last=TARGET_MIN - total + 0.4)
        log(f"episode was short; extended last shot to {total:.1f}s")
    if total > TARGET_MAX:
        voiced = synth_lines(story, work, 10.0, False)
        scenes, total = build_timeline(story, voiced, images, pad_in=0.30, gap=0.20, tail=0.45)
        log(f"episode was long; voices sped up 10% -> {total:.1f}s")
    if total > TARGET_MAX + 0.5:
        log(f"WARNING: episode is {total:.1f}s (target {TARGET_MIN:.0f}-{TARGET_MAX:.0f}s). Shorten the dialogue.")
    frames_total = int(round(total * FPS))
    total = frames_total / FPS
    log(f"timeline: {len(scenes)} scenes, {sum(len(s['lines']) for s in scenes)} lines, {total:.1f}s")

    # 4) caption file + per-scene moving clips
    ensure_fonts()
    ass_path = work / "captions.ass"
    assemble.build_ass(story, scenes, total, str(ass_path))
    clips = []
    for sc in scenes:
        f0 = int(round(sc["start"] * FPS))
        f1 = int(round(sc["end"] * FPS))
        frames = max(1, f1 - f0)
        clip = str(work / f"clip_{sc['index'] + 1:02d}.mp4")
        log(f"clip {sc['index'] + 1}/{len(scenes)}: {frames / FPS:.2f}s, motion={sc['motion']}")
        assemble.encode_scene_clip(sc["image"], frames / FPS, frames, sc["motion"], clip)
        clips.append(clip)
    silent = str(work / "silent.mp4")
    assemble.concat_clips(clips, silent, str(work))

    # 5) audio: voices + synthesised music bed + twist hit, then mux
    line_wavs = [ln for sc in scenes for ln in sc["lines"]]
    twist_at = None
    if not args.no_twist_sound and len(scenes) > TWIST_SCENE:
        twist_at = scenes[TWIST_SCENE]["start"] + 0.05
    audio = str(work / "audio.wav")
    assemble.build_audio(line_wavs, total, str(work), audio, music=not args.no_music, twist_at=twist_at)

    final = out_dir / f"{sid}.mp4"
    log("encoding final MP4...")
    assemble.mux_final(silent, audio, str(ass_path.resolve()), str(FONTS_DIR.resolve()),
                       str(work), str(final), title=story.get("title_ar", sid))

    dur = media.probe_duration(str(final))
    size_mb = final.stat().st_size / (1024 * 1024)
    meta = {
        "id": sid, "title_ar": story.get("title_ar"), "title_en": story.get("title_en"),
        "setting": story.get("setting"), "duration_s": round(dur, 2), "size_mb": round(size_mb, 2),
        "scenes": len(scenes), "youtube": story.get("youtube", {}),
        "source": story.get("source", "story_bank"),
    }
    (out_dir / f"{sid}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    if not args.keep_work:
        shutil.rmtree(work, ignore_errors=True)
    log(f"done in {time.time() - t0:.0f}s -> {final} ({dur:.1f}s, {size_mb:.2f} MB)")
    return final


def main() -> None:
    ap = argparse.ArgumentParser(description="Make one free Egyptian-Arabic short drama episode.")
    ap.add_argument("--story", default="auto", help="story id from stories/episodes.json, or 'auto'")
    ap.add_argument("--out-dir", default="episodes", help="where the MP4 is written (default: episodes)")
    ap.add_argument("--work-dir", default="build", help="scratch folder (default: build)")
    ap.add_argument("--fresh-images", action="store_true", help="ignore cached scene images")
    ap.add_argument("--fresh-voice", action="store_true", help="ignore cached voice lines")
    ap.add_argument("--no-music", action="store_true", help="no background music bed")
    ap.add_argument("--no-twist-sound", action="store_true", help="no low hit at the twist scene")
    ap.add_argument("--keep-work", action="store_true", help="keep scratch files in build/")
    args = ap.parse_args()
    make_episode(args.story, args)


if __name__ == "__main__":
    main()
