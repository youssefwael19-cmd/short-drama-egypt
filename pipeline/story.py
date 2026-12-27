"""Pick a story from the local story bank, or write a new one with Groq (optional).

If GROQ_API_KEY is set, one fresh episode is written by a free Groq model and
validated. If the key is missing or anything fails, the pipeline falls back to
stories/episodes.json so a daily run never breaks.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BANK = ROOT / "stories" / "episodes.json"

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")

SYSTEM_PROMPT = """أنت كاتب دراما قصيرة مصري. اكتب قصة قصيرة أصلية بالعامية المصرية لريلز عمودي مدته ٤٥ لـ ٦٠ ثانية.

القواعد:
- ٦ مشاهد بالظبط. كل مشهد فيه من سطر لـ ٣ أسطر حوار قصيرة جداً (كل سطر أقل من ١٥ كلمة).
- المجموع الكلي للحوار بين ٩٥ و ١٢٠ كلمة.
- شخصيتان أو ثلاث، بأسماء مصرية عادية، وفي مكان محدد وواقعي في مصر.
- أول سطر لازم يكون خطاف قوي يتقال في أول ٣ ثواني.
- مفاجأة قوية واحدة في المشهد الخامس أو السادس تغيّر معنى القصة.
- ممنوع: أشخاص حقيقيون، سياسة، دين، نصائح صحية أو مالية، عنف دموي، أو قصص مكررة (زي "أنا أبوك الحقيقي" أو "الوريث الظالم").
- اكتب حوار طبيعي جداً ومؤثر، من غير مبالغة.

أرجع JSON فقط بالشكل ده:
{
  "id": "daily-YYYY-MM-DD",
  "title_ar": "عنوان قصير من كلمتين أو ثلاثة",
  "title_en": "Short English title",
  "setting": "المكان والزمان بالعربي",
  "characters": [
    {"name": "اسم", "voice": "ar-EG-SalmaNeural", "rate": "+4%", "color": "#FFFFFF"},
    {"name": "اسم", "voice": "ar-EG-ShakirNeural", "rate": "-2%", "color": "#FFD27A"}
  ],
  "scenes": [
    {"image_prompt": "English cinematic vertical 9:16 photorealistic film-still prompt. Repeat full character descriptions (age, hair, clothes) and the place in every prompt. No text in image.", "lines": [{"who": "اسم", "text": "الحوار"}]}
  ],
  "youtube": {"title": "عنوان الفيديو", "description": "وصف قصير"}
}"""


def load_bank() -> list[dict]:
    data = json.loads(BANK.read_text(encoding="utf-8"))
    return data["episodes"]


def validate(story: dict) -> None:
    if not isinstance(story.get("scenes"), list) or not (5 <= len(story["scenes"]) <= 7):
        raise ValueError("story must have 5 to 7 scenes")
    chars = {c["name"]: c for c in story.get("characters", [])}
    if len(chars) < 1:
        raise ValueError("story needs characters")
    for c in chars.values():
        if not c.get("voice") or not c.get("name"):
            raise ValueError("character needs name and voice")
    words = 0
    for sc in story["scenes"]:
        if not sc.get("image_prompt") or not sc.get("lines"):
            raise ValueError("scene needs image_prompt and lines")
        for ln in sc["lines"]:
            if ln.get("who") not in chars:
                raise ValueError(f"unknown speaker: {ln.get('who')}")
            if not ln.get("text"):
                raise ValueError("empty line")
            words += len(ln["text"].split())
    if not (70 <= words <= 160):
        raise ValueError(f"dialogue word count out of range: {words}")
    story.setdefault("id", "episode")
    story.setdefault("title_ar", "قصة قصيرة")
    story.setdefault("seed", 1000)


def groq_story() -> dict | None:
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        return None
    today = dt.date.today().isoformat()
    body = {
        "model": GROQ_MODEL,
        "temperature": 0.9,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"اكتب حلقة جديدة بتاريخ {today}. غير المكان والشخصيات والمفاجأة عن أي قصة تانية."},
        ],
    }
    try:
        req = urllib.request.Request(
            GROQ_URL,
            data=json.dumps(body).encode("utf-8"),
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=90) as r:
            data = json.loads(r.read().decode("utf-8"))
        story = json.loads(data["choices"][0]["message"]["content"])
        story["id"] = f"daily-{today}"
        story["seed"] = int(dt.date.today().strftime("%y%m%d"))
        story["source"] = "groq"
        validate(story)
        print(f"[story] Groq wrote a new episode: {story['id']}", flush=True)
        return story
    except Exception as e:  # network, bad JSON, invalid story: fall back
        print(f"[story] Groq failed ({e}); using the local story bank", flush=True)
        return None


def pick_story(story_arg: str = "auto") -> dict:
    if story_arg not in ("auto", "", None):
        for s in load_bank():
            if s["id"] == story_arg:
                validate(s)
                return s
        raise SystemExit(f"story id not found in story bank: {story_arg}")
    story = groq_story()
    if story is None:
        bank = load_bank()
        day = dt.date.today().timetuple().tm_yday
        story = bank[day % len(bank)]
        validate(story)
        print(f"[story] using story bank episode: {story['id']}", flush=True)
    return story
