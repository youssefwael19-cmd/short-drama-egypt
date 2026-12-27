#!/usr/bin/env python3
"""Optional: upload an episode to YouTube with the free YouTube Data API.

This is NOT used for the sample. It only runs when you add the secret
YOUTUBE_TOKEN_JSON (an authorised OAuth token) and run it yourself / from the
workflow. Needs:  pip install -r requirements-upload.txt
Total API cost: $0 (quota is free; one upload per day is far below the limit).

Usage:  python pipeline/upload_youtube.py episodes/<id>.mp4
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit("usage: upload_youtube.py <video.mp4>")
    video = Path(sys.argv[1])
    meta_path = video.with_suffix(".json")
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    token_json = os.environ.get("YOUTUBE_TOKEN_JSON")
    if not token_json:
        raise SystemExit("YOUTUBE_TOKEN_JSON is not set. See README (YouTube section).")

    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    info = json.loads(token_json)
    creds = Credentials.from_authorized_user_info(info)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
    yt = build("youtube", "v3", credentials=creds)

    yt_meta = meta.get("youtube", {})
    body = {
        "snippet": {
            "title": (yt_meta.get("title") or meta.get("title_ar") or video.stem)[:95],
            "description": yt_meta.get("description", ""),
            "tags": ["قصة قصيرة", "دراما", "مصرية", "short drama"],
            "categoryId": "24",  # Entertainment
            "defaultLanguage": "ar",
            "defaultAudioLanguage": "ar",
        },
        "status": {"privacyStatus": os.environ.get("YT_PRIVACY", "public"), "selfDeclaredMadeForKids": False},
    }
    media = MediaFileUpload(str(video), mimetype="video/mp4", resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        status, resp = req.next_chunk()
        if status:
            print(f"upload {int(status.progress() * 100)}%", flush=True)
    print("https://youtu.be/" + resp["id"])


if __name__ == "__main__":
    main()
