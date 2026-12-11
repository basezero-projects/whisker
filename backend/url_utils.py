"""URL normalization so the same video pasted from different contexts dedupes.

Rules:
- YouTube/youtu.be  → canonicalize to `https://www.youtube.com/watch?v=<id>`
  (preserves `list` if present so playlists stay distinct from single videos;
  drops `t`, `feature`, `si`, `pp`, UTM params, etc.)
- Generic URLs      → remove common tracking params (UTM, `fbclid`, `gclid`,
  `si`, `ref`, `ref_src`, `mc_cid`, `mc_eid`, `igshid`). Keep path, other
  query params, fragment.
- Returns the original URL unchanged if it can't be parsed.
"""
from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse


_TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "utm_id", "utm_name", "utm_reader", "utm_referrer",
    "fbclid", "gclid", "gbraid", "wbraid", "msclkid", "dclid", "yclid",
    "igshid", "ig_mid", "twclid",
    "mc_cid", "mc_eid",
    "ref", "ref_src", "ref_url", "referrer",
    "si",          # YouTube/Spotify sharing tracker
    "pp",          # YouTube share-id tracker
    "feature",     # YouTube referral context
    "ab_channel",  # YouTube channel hint — purely informational
    "app",         # YouTube mobile-share hint
    "kw",          # some news sites
}

_YOUTUBE_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
    "youtu.be",
}

_TIKTOK_HOSTS = {
    "tiktok.com", "www.tiktok.com", "m.tiktok.com",
}


def normalize_url(raw: str) -> str:
    raw = (raw or "").strip()
    if not raw:
        return raw
    try:
        parsed = urlparse(raw)
    except Exception:
        return raw
    if not parsed.scheme or not parsed.netloc:
        return raw

    host = parsed.netloc.lower()

    if host in _YOUTUBE_HOSTS:
        return _normalize_youtube(parsed)

    if host in _TIKTOK_HOSTS:
        # TikTok photo-slideshow URLs use /@user/photo/<id> but yt-dlp's
        # extractor only handles /video/<id>. The numeric ID is the same, so
        # rewrite the path so we can pull the background audio track.
        path = parsed.path.replace("/photo/", "/video/", 1)
        kept = [(k, v) for k, v in parse_qsl(parsed.query) if k.lower() not in _TRACKING_PARAMS]
        # `q` and `t` are share-tracking params TikTok tacks onto copied URLs;
        # already in _TRACKING_PARAMS-adjacent territory but belt-and-braces.
        kept = [(k, v) for k, v in kept if k.lower() not in {"q", "t"}]
        return urlunparse(
            parsed._replace(netloc=host, path=path, query=urlencode(kept, doseq=True), fragment="")
        )

    # Generic: strip tracking params, keep everything else; drop fragment.
    kept = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_PARAMS
    ]
    new_query = urlencode(kept, doseq=True)
    return urlunparse(
        parsed._replace(
            netloc=host,
            query=new_query,
            fragment="",
        )
    )


def _normalize_youtube(parsed) -> str:
    """Collapse every YouTube URL variant to a canonical watch URL."""
    host = parsed.netloc.lower()
    query = dict(parse_qsl(parsed.query, keep_blank_values=False))
    video_id: str | None = None

    if host == "youtu.be":
        # youtu.be/<id>?t=... → v=<id>
        path = parsed.path.strip("/")
        if path:
            video_id = path.split("/")[0]
    elif parsed.path == "/watch":
        video_id = query.get("v")
    elif parsed.path.startswith("/shorts/"):
        video_id = parsed.path.split("/")[2] if len(parsed.path.split("/")) > 2 else None
    elif parsed.path.startswith("/embed/"):
        video_id = parsed.path.split("/")[2] if len(parsed.path.split("/")) > 2 else None
    elif parsed.path.startswith("/live/"):
        video_id = parsed.path.split("/")[2] if len(parsed.path.split("/")) > 2 else None

    if not video_id:
        # Not a recognizable single-video URL (playlist index, channel, etc.).
        # Strip tracking params only, keep shape.
        kept = [(k, v) for k, v in query.items() if k.lower() not in _TRACKING_PARAMS]
        return urlunparse(
            parsed._replace(
                netloc="www.youtube.com" if host != "youtu.be" else host,
                query=urlencode(kept, doseq=True),
                fragment="",
            )
        )

    kept_params: list[tuple[str, str]] = [("v", video_id)]
    # Preserve playlist context — same video within different playlists is
    # arguably still the same video, but the user may have transcribed it
    # as part of a playlist, so keep `list` to avoid surprises.
    if "list" in query:
        kept_params.append(("list", query["list"]))
    return urlunparse((
        "https", "www.youtube.com", "/watch",
        "", urlencode(kept_params, doseq=True), "",
    ))
