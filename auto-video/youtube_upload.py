#!/usr/bin/env python3
"""youtube_upload.py — upload the latest episode to YouTube via the Data API.

Reuses the SAME OAuth secrets the old publish.yml uses (already in repo secrets):
  YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN

Usage:  python youtube_upload.py <workdir>
Reads <workdir>/final.mp4, thumbnail.png, description.txt, metadata.json.
Uploads public, categoryId=27 (Education), with the chapters description, and
sets the thumbnail. Writes youtube_id back into metadata.json.

If the secrets are missing or the refresh fails, it prints a clear message and
exits non-zero so the workflow step fails loudly (the artifact is still uploaded).
"""
import json, os, sys


def main():
    if len(sys.argv) < 2:
        print("usage: youtube_upload.py <workdir>", file=sys.stderr); sys.exit(2)
    workdir = sys.argv[1]
    video = os.path.join(workdir, "final.mp4")
    thumb = os.path.join(workdir, "thumbnail.png")
    desc_path = os.path.join(workdir, "description.txt")
    meta_path = os.path.join(workdir, "metadata.json")

    for p in (video, desc_path, meta_path):
        if not os.path.exists(p):
            print(f"[youtube] missing {p}", file=sys.stderr); sys.exit(1)

    cid = os.environ.get("YOUTUBE_CLIENT_ID")
    csec = os.environ.get("YOUTUBE_CLIENT_SECRET")
    refresh = os.environ.get("YOUTUBE_REFRESH_TOKEN")
    if not (cid and csec and refresh):
        print("[youtube] YOUTUBE_CLIENT_ID / SECRET / REFRESH_TOKEN not set — "
              "skipping upload (set them as repo secrets + YOUTUBE_UPLOAD=true var)",
              file=sys.stderr)
        sys.exit(3)

    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(
        token=None, refresh_token=refresh,
        client_id=cid, client_secret=csec,
        token_uri="https://oauth2.googleapis.com/token",
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    creds.refresh(Request())
    yt = build("youtube", "v3", credentials=creds)

    meta = json.load(open(meta_path))
    desc = open(desc_path).read()
    # metadata now carries the full curiosity-gap title incl. brand; older
    # episodes had the bare Wikipedia subject — brand those too
    title = (meta.get("title") or "").strip()
    if "Quite Clarified" not in title:
        title = f"{title} — Quite Clarified"
    title = title[:100]

    body = {
        "snippet": {
            "title": title,
            "description": desc,
            "tags": ["motivation", "psychology", "mindset",
                     "self improvement", "quite clarified"],
            "categoryId": "27",   # Education
        },
        "status": {"privacyStatus": os.environ.get("YT_PRIVACY", "public"),
                   "selfDeclaredMadeForKids": False},
    }
    media = MediaFileUpload(video, mimetype="video/mp4",
                            resumable=True, chunksize=8 * 1024 * 1024)
    print(f"[youtube] uploading privacyStatus={body['status']['privacyStatus']} "
          f"categoryId={body['snippet']['categoryId']}", flush=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        status, resp = req.next_chunk()
        if status:
            print(f"  upload {int(status.progress() * 100)}%", flush=True)
    vid = resp["id"]
    print(f"[youtube] video live: https://youtu.be/{vid}")

    if os.path.exists(thumb):
        try:
            yt.thumbnails().set(videoId=vid,
                                media_body=MediaFileUpload(thumb)).execute()
            print("[youtube] thumbnail set")
        except Exception as e:
            print(f"[youtube] thumbnail skipped: {e}", file=sys.stderr)

    meta["youtube_id"] = vid
    json.dump(meta, open(meta_path, "w"), indent=2)
    # also drop a small marker the workflow can commit
    open(os.path.join(workdir, "uploaded.txt"), "w").write(vid)


if __name__ == "__main__":
    main()
