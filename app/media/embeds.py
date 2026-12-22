import re
from urllib.parse import quote, urlsplit


_YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_TIKTOK_ID = re.compile(r"/video/(\d+)")
_INSTAGRAM_PATH = re.compile(r"^/(?:p|reel|tv)/([A-Za-z0-9_-]+)/?")


def trusted_embed_url(url):
    if not url:
        return None
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if parsed.scheme != "https":
        return None
    host = (parsed.hostname or "").lower().removeprefix("www.")
    path = parsed.path.rstrip("/")

    if host in {"youtube.com", "m.youtube.com", "youtube-nocookie.com"}:
        video_id = None
        if path == "/watch":
            from urllib.parse import parse_qs
            video_id = parse_qs(parsed.query).get("v", [None])[0]
        else:
            match = re.fullmatch(r"/(?:embed|shorts)/([A-Za-z0-9_-]{11})", path)
            video_id = match.group(1) if match else None
        if video_id and _YOUTUBE_ID.fullmatch(video_id):
            return f"https://www.youtube-nocookie.com/embed/{video_id}"

    if host == "youtu.be":
        video_id = path.lstrip("/")
        if _YOUTUBE_ID.fullmatch(video_id):
            return f"https://www.youtube-nocookie.com/embed/{video_id}"

    if host == "tiktok.com":
        match = _TIKTOK_ID.search(path)
        if match:
            return f"https://www.tiktok.com/embed/v2/{match.group(1)}"

    if host == "instagram.com":
        match = _INSTAGRAM_PATH.match(path)
        if match:
            post_type = path.split("/", 2)[1]
            return f"https://www.instagram.com/{post_type}/{match.group(1)}/embed/"

    if host in {"facebook.com", "fb.watch"}:
        plugin = "video.php" if "/videos/" in path or host == "fb.watch" else "post.php"
        return (
            f"https://www.facebook.com/plugins/{plugin}?href="
            f"{quote(url, safe='')}&show_text=false"
        )

    return None
