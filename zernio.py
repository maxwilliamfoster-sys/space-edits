"""Zernio (zernio.com): posts the edits that carry a real TikTok sound, because Buffer cannot attach one.

Free plan: 2 TikTok accounts, unlimited posts. The workspace is shared with GifTok, so everything here is limited to
@mcfiddler.bob by username. Until that account is connected target_account() is None and the bot keeps posting through
Buffer with its own music: connecting it on zernio.com is the only switch.
"""
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

API = "https://zernio.com/api/v1"
USERNAME = os.environ.get("ZERNIO_TIKTOK_USERNAME") or "mcfiddler.bob"
UNSENT = ("scheduled", "publishing")
STATUS = {"published": "sent", "failed": "error", "partial": "error"}   # Zernio's word -> the word posted.json uses


class ZernioError(RuntimeError):
    pass


def on():
    return bool(os.environ.get("ZERNIO_API_KEY"))


def call(method, path, **kw):
    if not on():
        raise ZernioError("ZERNIO_API_KEY not set")
    try:
        r = requests.request(method, API + path, headers={"Authorization": f"Bearer {os.environ['ZERNIO_API_KEY']}"}, timeout=60, **kw)
    except requests.RequestException as e:
        raise ZernioError(f"{method} {path.split('?')[0]}: {type(e).__name__}") from None
    if not r.ok:
        raise ZernioError(f"{method} {path.split('?')[0]} -> {r.status_code} {r.text[:300]}")
    return r.json()


def _tiktoks():
    return [a for a in call("GET", "/accounts")["accounts"] if a.get("platform") == "tiktok" and a.get("isActive", True)]


def target_account(accounts=None):
    """Zernio's id for @mcfiddler.bob, or None while it is not connected (or needs reconnecting)."""
    for a in _tiktoks() if accounts is None else accounts:
        if (a.get("username") or "").lower().lstrip("@") == USERNAME.lower() and not a.get("needsReconnection"):
            return a["_id"]
    return None


def chart(account_id):
    """country code -> that country's 100 charting tracks (tiktok_sounds.refresh)."""
    return lambda cc: call("GET", f"/accounts/{account_id}/tiktok/commercial-music", params={"countryCode": cc}).get("tracks", [])


def _mine(post, account_id):
    for p in post.get("platforms", []):
        acc = p.get("accountId")
        if (acc.get("_id") if isinstance(acc, dict) else acc) == account_id:
            return p
    return None


def _posts(account_id, start, end):
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    data = call("GET", "/posts", params={"limit": 200, "fromDate": start.strftime(fmt), "toDate": end.strftime(fmt)})
    return [p for p in data.get("posts", []) if _mine(p, account_id)]


def pending_posts(account_id, now=None):
    """Posts still waiting, in the shape publish.pending_posts returns, so both queues count towards the 3 a day."""
    now = now or datetime.now(timezone.utc)
    return [{"id": p["_id"], "dueAt": p["scheduledFor"], "text": p.get("content") or ""}
            for p in _posts(account_id, now - timedelta(hours=2), now + timedelta(days=10))
            if p.get("status") in UNSENT and p.get("scheduledFor")]


def post_statuses(ids):
    """{post id: {status, sentAt, externalLink, error}} in Buffer's words; None = deleted on Zernio."""
    out = {}
    for pid in ids:
        try:
            p = call("GET", f"/posts/{pid}")
        except ZernioError as e:
            if "-> 404" in str(e):
                out[pid] = None
                continue
            raise
        p = p.get("post", p)
        t = next((x for x in p.get("platforms", []) if x.get("platform") == "tiktok"), {})
        out[pid] = {"id": pid, "status": STATUS.get(p.get("status"), p.get("status")), "sentAt": t.get("publishedAt") or p.get("publishedAt"),
                    "externalLink": t.get("platformPostUrl"), "error": {"message": t.get("errorMessage") or t.get("error") or "unknown error"}}
    return out


def upload(path):
    path = Path(path)
    pre = call("POST", "/media/presign", json={"filename": path.name, "contentType": "video/mp4", "size": path.stat().st_size})
    if not (pre.get("uploadUrl") and pre.get("publicUrl")):
        raise ZernioError("presign returned no upload link")
    try:
        with open(path, "rb") as fh:
            r = requests.put(pre["uploadUrl"], data=fh, headers={"Content-Type": "video/mp4"}, timeout=300)
    except requests.RequestException as e:      # its text holds the signed upload link, and errors end up in this public repo
        raise ZernioError(f"upload: {type(e).__name__}") from None
    if not r.ok:
        raise ZernioError(f"upload -> {r.status_code}")
    return pre["publicUrl"]


def schedule(account_id, path, caption, due, sound, thumb_ms=2500):
    """Schedule one video with a TikTok sound attached. sound = tiktok_sounds.settings(...). Returns {"id": post id}."""
    base = {"privacyLevel": "PUBLIC_TO_EVERYONE", "allowComment": True, "allowDuet": True, "allowStitch": True,
            "contentPreviewConfirmed": True, "expressConsentGiven": True, "videoMadeWithAi": False, "videoCoverTimestampMs": thumb_ms}
    body = {"content": caption, "mediaItems": [{"url": upload(path), "type": "video"}],
            "platforms": [{"platform": "tiktok", "accountId": account_id, "platformSpecificData": base}],
            "scheduledFor": due.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tiktokSettings": {**base, **sound}}        # v1 merges this into the TikTok entry (GifTok, 21 Dec 2026)
    post = call("POST", "/posts", json=body)
    post = post.get("post", post)
    if not post.get("_id"):
        raise ZernioError("Zernio returned no post id")
    return {"id": post["_id"]}


def sent_posts(account_id, now=None, days=60):
    """Sent posts with their numbers, in the shape analytics.rows reads from Buffer."""
    out, page = [], 1
    while page <= 5:
        d = call("GET", "/analytics", params={"limit": 100, "page": page, "accountId": account_id})
        for p in d.get("posts", []):
            if not p.get("latePostId"):
                continue
            a, watch = p.get("analytics") or {}, (p.get("analytics") or {}).get("igReelsAvgWatchTime")
            out.append({"id": p.get("latePostId"), "sentAt": p.get("publishedAt") or p.get("scheduledFor"), "externalLink": p.get("platformPostUrl"),
                        "metrics": dict(views=a.get("views"), likes=a.get("likes"), comments=a.get("comments"), shares=a.get("shares"),
                                        saves=a.get("saves"), averageTimeWatched=round(watch / 1000, 1) if watch else None)})
        if page >= (d.get("pagination") or {}).get("pages", 1):
            break
        page += 1
    return out
