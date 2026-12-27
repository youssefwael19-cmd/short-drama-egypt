"""Build the caption file (ASS, RTL Arabic), moving clips and the final MP4."""
from __future__ import annotations

import os
from pathlib import Path

from media import run

W, H, FPS = 1080, 1920, 30

# zoom is always >= 1.15 and the visible window never goes below 94% of the image
# height, so the small free-tier corner mark (bottom-right, ~95-99% height) stays
# outside the frame on every motion.
MOTIONS = {
    "in":    ("1.15+0.11*on/{d}", "iw/2-(iw/zoom/2)", "(ih-ih/zoom)/2-(ih-ih/zoom)*0.40*on/{d}"),
    "out":   ("1.26-0.11*on/{d}", "iw/2-(iw/zoom/2)", "(0.94-1/zoom)*ih*on/{d}"),
    "left":  ("1.20", "(iw-iw/zoom)*on/{d}", "ih/2-(ih/zoom/2)"),
    "right": ("1.20", "(iw-iw/zoom)*(1-on/{d})", "ih/2-(ih/zoom/2)"),
    "up":    ("1.20", "iw/2-(iw/zoom/2)", "(0.94-1/zoom)*ih*on/{d}"),
    "down":  ("1.20", "iw/2-(iw/zoom/2)", "(0.94-1/zoom)*ih*(1-on/{d})"),
}
MOTION_ORDER = ["in", "out", "left", "up", "right", "down", "in"]
PUNCT = ".،,:!؟…؛"


def fmt_ts(t: float) -> str:
    t = max(0.0, t)
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def wrap_arabic(text: str, max_chars: int = 29) -> list[str]:
    """Break an Arabic caption into 1-3 short lines, preferring punctuation breaks."""
    text = " ".join(text.split())
    if len(text) <= max_chars:
        return [text]
    words = text.split()
    # 1) best split at a punctuation mark (including "...")
    best = None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        if len(a) <= max_chars and len(b) <= max_chars and words[i - 1][-1] in PUNCT:
            score = abs(len(a) - len(b))
            if best is None or score < best[0]:
                best = (score, [a, b])
    if best:
        return best[1]
    # 2) balanced split on a word boundary, never after a very short word
    for limit in (max_chars, max_chars + 2):
        cand = None
        for i in range(1, len(words)):
            if len(words[i - 1]) <= 2:
                continue
            a, b = " ".join(words[:i]), " ".join(words[i:])
            if len(a) <= limit and len(b) <= limit:
                score = abs(len(a) - len(b))
                if cand is None or score < cand[0]:
                    cand = (score, [a, b])
        if cand:
            return cand[1]
    # 3) greedy fallback
    lines: list[str] = []
    cur = ""
    for w in words:
        c = f"{cur} {w}".strip()
        if len(c) <= max_chars or not cur:
            cur = c
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _ass_color(hex_color: str) -> str:
    """#RRGGBB -> &H00BBGGRR"""
    h = hex_color.strip().lstrip("#")
    if len(h) != 6:
        return "&H00FFFFFF"
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def build_ass(story: dict, timeline: list[dict], total: float, ass_path: str) -> None:
    colors = {c["name"]: _ass_color(c.get("color", "#FFFFFF")) for c in story["characters"]}
    out = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {W}",
        f"PlayResY: {H}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "YCbCr Matrix: TV.709",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Cap,Tajawal,64,&H00FFFFFF,&H00FFFFFF,&H00000000,&H99000000,-1,0,0,0,100,100,0,0,1,6,3,2,50,50,350,1",
        "Style: Title,Tajawal,108,&H00E6F7FF,&H00FFFFFF,&H00101010,&H99000000,-1,0,0,0,100,100,0,0,1,8,4,8,60,60,200,1",
        "Style: End,Tajawal,58,&H00E6F7FF,&H00FFFFFF,&H00101010,&H99000000,-1,0,0,0,100,100,0,0,1,6,3,8,60,60,300,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    title = story.get("title_ar", "")
    if title:
        out.append(f"Dialogue: 1,{fmt_ts(0.15)},{fmt_ts(3.00)},Title,,0,0,0,,{{\\fad(220,380)}}{title}")
    for sc in timeline:
        for ln in sc["lines"]:
            text = r"\N".join(wrap_arabic(ln["text"]))
            color = colors.get(ln["who"], "&H00FFFFFF")
            start = ln["start"]
            end = min(ln["end"] + 0.22, sc["end"] - 0.02)
            out.append(
                f"Dialogue: 0,{fmt_ts(start)},{fmt_ts(end)},Cap,,0,0,0,,"
                f"{{\\fad(110,110)\\c{color}}}{text}")
    Path(ass_path).write_text("\n".join(out) + "\n", encoding="utf-8")


def make_fonts_conf(fonts_dir: str, work_dir: str) -> str:
    """libass needs fontconfig; some machines (CI, sandboxes) have no default config."""
    conf = Path(work_dir) / "fonts.conf"
    cache = Path(work_dir) / "fontcache"
    cache.mkdir(parents=True, exist_ok=True)
    conf.write_text(
        '<?xml version="1.0"?>\n<!DOCTYPE fontconfig SYSTEM "fonts.dtd">\n<fontconfig>\n'
        f"  <dir>{os.path.abspath(fonts_dir)}</dir>\n"
        f"  <cachedir>{os.path.abspath(str(cache))}</cachedir>\n"
        "</fontconfig>\n", encoding="utf-8")
    return str(conf.resolve())


def encode_scene_clip(img: str, dur: float, frames: int, motion: str, out: str) -> None:
    z, x, y = MOTIONS[motion]
    d = max(1, frames - 1)
    vf = (
        "scale=3240:5760:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=3240:5760,"
        f"zoompan=z='{z.format(d=d)}':x='{x.format(d=d)}':y='{y.format(d=d)}':"
        f"d={frames}:s={W}x{H}:fps={FPS},"
        "format=yuv420p"
    )
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", img,
         "-vf", vf, "-frames:v", str(frames), "-r", str(FPS),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-an", out])


def concat_clips(clips: list[str], out: str, work_dir: str) -> None:
    lst = Path(work_dir) / "clips.txt"
    lst.write_text("".join(f"file '{os.path.abspath(c)}'\n" for c in clips), encoding="utf-8")
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
         "-i", str(lst), "-c", "copy", out])


def build_audio(line_wavs: list[dict], total: float, work_dir: str, out: str,
                music: bool = True, twist_at: float | None = None) -> None:
    from media import make_boom, make_music

    inputs: list[str] = []
    chains: list[str] = []
    labels: list[str] = []
    for i, ln in enumerate(line_wavs):
        inputs += ["-i", ln["wav"]]
        ms = int(round(ln["start"] * 1000))
        chains.append(f"[{i}:a]aresample=44100,adelay={ms}|{ms}[l{i}]")
        labels.append(f"[l{i}]")
    idx = len(line_wavs)

    if music:
        music_wav = str(Path(work_dir) / "music.wav")
        make_music(total, music_wav)
        inputs += ["-i", music_wav]
        chains.append(f"[{idx}:a]volume=1.0[m]")
        labels.append("[m]")
        idx += 1

    if twist_at is not None:
        boom_wav = str(Path(work_dir) / "boom.wav")
        make_boom(boom_wav)
        inputs += ["-i", boom_wav]
        ms = int(round(twist_at * 1000))
        chains.append(f"[{idx}:a]adelay={ms}|{ms},volume=0.55[b]")
        labels.append("[b]")
        idx += 1

    fc = ";".join(chains) + (
        f";{''.join(labels)}amix=inputs={len(labels)}:normalize=0:dropout_transition=0,"
        f"loudnorm=I=-14:TP=-1.5:LRA=11,atrim=0:{total:.3f},aresample=48000[aout]")
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *inputs,
         "-filter_complex", fc, "-map", "[aout]", "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", out])


def mux_final(silent_video: str, audio: str, ass_rel: str, fonts_dir: str, work_dir: str,
              out: str, title: str = "") -> None:
    conf = make_fonts_conf(fonts_dir, work_dir)
    env = dict(os.environ, FONTCONFIG_FILE=conf)
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
           "-i", silent_video, "-i", audio,
           "-vf", f"ass={ass_rel}:fontsdir={fonts_dir}",
           "-map", "0:v:0", "-map", "1:a:0",
           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-profile:v", "high", "-level", "4.1",
           "-pix_fmt", "yuv420p", "-r", str(FPS),
           "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
           "-movflags", "+faststart", "-shortest"]
    if title:
        cmd += ["-metadata", f"title={title}"]
    cmd += [out]
    run_in_env(cmd, env)


def run_in_env(cmd: list[str], env: dict) -> None:
    import subprocess
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({p.returncode}):\n{p.stderr[-1500:]}")
