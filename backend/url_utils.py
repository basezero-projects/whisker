"""URL normalization and validation so videos dedupe cleanly and only safe HTTP URLs pass."""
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
    "ab_channel",  # YouTube channel hint, purely informational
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


def is_youtube_url(url: str) -> bool:
    """Return True only when the parsed hostname is YouTube or youtu.be."""
    try:
        hostname = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return (
        hostname == "youtu.be"
        or hostname == "youtube.com"
        or hostname.endswith(".youtube.com")
    )


def validate_http_url(raw: str) -> str:
    """Validate that `raw` is a syntactically valid http(s) URL with a hostname.

    Returns the normalized URL string or raises ValueError.
    """
    cleaned = (raw or "").strip()
    if not cleaned:
        raise ValueError("URL is required")
    try:
        parsed = urlparse(cleaned)
    except ValueError as exc:
        raise ValueError("Invalid URL") from exc
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only http and https URLs are supported")
    return normalize_url(cleaned)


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

    hostname = (parsed.hostname or "").lower()
    netloc = parsed.netloc.lower()

    if hostname in _YOUTUBE_HOSTS or hostname.endswith(".youtube.com"):
        return _normalize_youtube(parsed)

    if hostname in _TIKTOK_HOSTS:
        # TikTok photo-slideshow URLs use /@user/photo/<id> but yt-dlp's
        # extractor only handles /video/<id>. The numeric ID is the same, so
        # rewrite the path to pull the background audio track.
        path = parsed.path.replace("/photo/", "/video/", 1)
        kept = [(k, v) for k, v in parse_qsl(parsed.query) if k.lower() not in _TRACKING_PARAMS]
        kept = [(k, v) for k, v in kept if k.lower() not in {"q", "t"}]
        return urlunparse(
            parsed._replace(netloc=netloc, path=path, query=urlencode(kept, doseq=True), fragment="")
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
            netloc=netloc,
            query=new_query,
            fragment="",
        )
    )


def _normalize_youtube(parsed) -> str:
    """Collapse every YouTube URL variant to a canonical watch URL."""
    hostname = (parsed.hostname or "").lower()
    query = dict(parse_qsl(parsed.query, keep_blank_values=False))
    video_id: str | None = None

    if hostname == "youtu.be":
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
        kept = [(k, v) for k, v in query.items() if k.lower() not in _TRACKING_PARAMS]
        return urlunparse(
            parsed._replace(
                netloc="www.youtube.com" if hostname != "youtu.be" else hostname,
                query=urlencode(kept, doseq=True),
                fragment="",
            )
        )

    kept_params: list[tuple[str, str]] = [("v", video_id)]
    if "list" in query:
        kept_params.append(("list", query["list"]))
    return urlunparse((
        "https", "www.youtube.com", "/watch",
        "", urlencode(kept_params, doseq=True), "",
    ))
