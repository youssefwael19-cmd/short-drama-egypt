"""Free media helpers: Pollinations images, edge-tts voices, ffmpeg audio beds."""
from __future__ import annotations

import asyncio
import os
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request


def log(msg: str) -> None:
    print(f"[media] {msg}", flush=True)


def run(cmd: list[str], cwd: str | None = None) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"command failed ({r.returncode}): {' '.join(map(str, cmd))[:300]}\n{r.stderr[-1200:]}")
    return r


def probe_duration(path: str) -> float:
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path])
    return float(r.stdout.strip())


# --------------------------------------------------------------------------- images

def _retry_delay(body: str, headers, attempt: int) -> float:
    m = re.search(r"retry after\s+(\d+)\s*s", body, re.I)
    if m:
        return min(90.0, int(m.group(1)) + 2.0)
    ra = headers.get("Retry-After") if headers else None
    if ra and str(ra).strip().isdigit():
        return min(120.0, int(str(ra).strip()) + 2.0)
    return min(60.0, 8.0 * (attempt + 1))


def fetch_image(prompt: str, dest: str, seed: int, width: int = 1080, height: int = 1920,
                fresh: bool = False) -> str:
    """Download one image from Pollinations (free, no key). Waits on the free rate limit."""
    if not fresh and os.path.exists(dest) and os.path.getsize(dest) > 5000:
        log(f"reuse image {os.path.basename(dest)}")
        return dest
    query = urllib.parse.urlencode({"width": width, "height": height, "nologo": "true", "seed": seed})
    url = "https://image.pollinations.ai/prompt/" + urllib.parse.quote(prompt, safe="") + "?" + query
    last = "unknown error"
    for attempt in range(12):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "short-drama-pipeline/1.0", "Accept": "image/*"})
            with urllib.request.urlopen(req, timeout=180) as r:
                data = r.read()
            if data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n":
                with open(dest, "wb") as f:
                    f.write(data)
                log(f"saved {os.path.basename(dest)} ({len(data) // 1024} KB)")
                return dest
            last = data[:300].decode("utf-8", "ignore")
            wait = _retry_delay(last, None, attempt)
            log(f"image not ready yet ({last[:70]}...), waiting {wait:.0f}s")
            time.sleep(wait)
        except urllib.error.HTTPError as e:
            body = e.read()[:400].decode("utf-8", "ignore")
            last = body or str(e)
            wait = _retry_delay(body, e.headers, attempt)
            log(f"image HTTP {e.code}, waiting {wait:.0f}s")
            time.sleep(wait)
        except Exception as e:  # network hiccup
            last = str(e)
            log(f"image error ({e}), retrying")
            time.sleep(10)
    raise RuntimeError(f"Pollinations failed for {dest}: {last[:200]}")


def fallback_image(dest: str, seed: int = 1) -> str:
    """Offline-safe last resort so an episode can still render."""
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
           "-i", f"gradients=s=1080x1920:c0=0x14202e:c1=0x4a2f1c:c2=0x1c1c28:nb_colors=3:seed={seed}:d=1",
           "-frames:v", "1", "-update", "1", "-q:v", "3", dest]
    try:
        run(cmd)
        if os.path.exists(dest) and os.path.getsize(dest) > 2000:
            return dest
    except Exception:
        pass
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
         "-i", "color=c=0x1c2733:s=1080x1920:d=1", "-frames:v", "1", "-update", "1", dest])
    return dest


# --------------------------------------------------------------------------- voice

async def _edge_save(text: str, voice: str, rate: str, mp3: str) -> None:
    import edge_tts
    await edge_tts.Communicate(text, voice, rate=rate).save(mp3)


def tts_line(text: str, voice: str, rate: str, mp3: str, wav: str) -> float:
    """Egyptian Arabic voice with edge-tts (free, no key). Returns trimmed duration."""
    last = None
    for attempt in range(6):
        try:
            asyncio.run(_edge_save(text, voice, rate, mp3))
            if os.path.exists(mp3) and os.path.getsize(mp3) > 1500:
                break
        except Exception as e:
            last = e
            wait = min(45, 6 + attempt * 8)
            log(f"edge-tts hiccup ({str(e)[:60]}...), retry in {wait}s")
            time.sleep(wait)
    else:
        raise RuntimeError(f"edge-tts failed: {last}")
    time.sleep(1.0)  # small gap so the free endpoint does not rate-limit us
    trim = ("aresample=44100,areverse,"
            "silenceremove=start_periods=1:start_duration=0:start_threshold=-45dB,areverse")
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", mp3,
         "-af", trim, "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", wav])
    dur = probe_duration(wav)
    if dur < 0.2:
        raise RuntimeError(f"edge-tts returned empty audio for: {text[:40]}")
    return dur


# --------------------------------------------------------------------------- music

def _music_expr() -> str:
    # Slow A-minor pad: soft, tense, cinematic. 100% synthesised, no licence needed.
    return ("0.12*sin(2*PI*110*t)*(0.72+0.28*sin(2*PI*0.11*t))"
            "+0.085*sin(2*PI*164.81*t)*(0.7+0.3*sin(2*PI*0.07*t+1.0))"
            "+0.07*sin(2*PI*220*t)*(0.65+0.35*sin(2*PI*0.05*t+2.0))"
            "+0.05*sin(2*PI*261.63*t)*(0.6+0.4*sin(2*PI*0.09*t+0.5))"
            "+0.04*sin(2*PI*329.63*t)*(0.6+0.4*sin(2*PI*0.13*t+1.7))")


def make_music(total: float, dest: str) -> None:
    fade_out = max(0.0, total - 2.8)
    af = (f"lowpass=f=1400,aecho=0.8:0.7:120|260:0.28|0.18,"
          f"afade=t=in:d=1.6,afade=t=out:st={fade_out:.3f}:d=2.8,volume=0.32")
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
         "-i", f"aevalsrc={_music_expr()}:s=44100:d={total:.3f}",
         "-af", af, "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", dest])


def make_boom(dest: str, dur: float = 2.4) -> None:
    expr = "0.9*sin(2*PI*48*t)*exp(-2.2*t)+0.28*sin(2*PI*96*t)*exp(-3.5*t)"
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
         "-i", f"aevalsrc={expr}:s=44100:d={dur:.2f}",
         "-af", "lowpass=f=320,afade=t=in:d=0.01", "-ac", "2", "-ar", "44100",
         "-c:a", "pcm_s16le", dest])


# --------------------------------------------------------------------------- fonts

def download_file(url: str, dest: str, min_bytes: int = 10000, tries: int = 4) -> str:
    """Small helper for static assets (the OFL Arabic font)."""
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "short-drama-pipeline/1.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            if len(data) >= min_bytes:
                with open(dest, "wb") as f:
                    f.write(data)
                return dest
            last = f"file too small ({len(data)} bytes)"
        except Exception as e:
            last = e
        time.sleep(3 + attempt * 3)
    raise RuntimeError(f"could not download {url}: {last}")
