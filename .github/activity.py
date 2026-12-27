"""Build the Spotify card and publish only nonempty activity cards."""
import base64
import json
import os
import shutil
import sys
import xml.etree.ElementTree as ET
from html import escape
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen


def request(url, **options):
    with urlopen(Request(url, **options), timeout=20) as r:
        return json.load(r)


def recent():
    client, secret, refresh = map(str.strip, os.environ["SPOTIFY_TOKENS"].split(","))
    auth = base64.b64encode(f"{client}:{secret}".encode()).decode()
    token = request("https://accounts.spotify.com/api/token",
                    data=urlencode(dict(grant_type="refresh_token", refresh_token=refresh)).encode(),
                    headers={"Authorization": "Basic " + auth})
    # No time cursor: the latest songs should survive a long listening break.
    history = request("https://api.spotify.com/v1/me/player/recently-played?limit=50",
                      headers={"Authorization": "Bearer " + token["access_token"]})
    tracks = {}
    for item in history["items"]:
        t = item.get("track") or {}
        name = (t.get("name") or "").strip()
        artist = ", ".join(a["name"] for a in t.get("artists", []) if a.get("name"))
        if name and artist:
            tracks.setdefault(t.get("id") or (name, artist), (name, artist, t.get("album") or {}))
        if len(tracks) == 3:
            break
    return list(tracks.values())


def cover(album):
    for image in sorted(album.get("images", []), key=lambda i: abs((i.get("width") or 0)-96)):
        url = image["url"]
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.hostname not in {"i.scdn.co", "image-cdn-ak.spotifycdn.com", "image-cdn-fa.spotifycdn.com"}:
            continue
        with urlopen(url, timeout=12) as r:
            data = r.read(500001)
        if len(data) <= 500000 and data.startswith(b"\xff\xd8"):
            return "data:image/jpeg;base64," + base64.b64encode(data).decode()
    return ""


def render(tracks):
    rows = []
    for name, artist, album in tracks:
        src = cover(album)
        art = f'<img src="{src}" alt=""/>' if src else '<span class="blank"></span>'
        rows.append(f'<div class="track">{art}<div class="infos">'
                    f'<div class="name">{escape(name.lower())}</div>'
                    f'<div class="artist">{escape(artist.lower())}</div></div></div>')
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="480" height="182" viewBox="0 0 480 182">
<style>
.list {{font:14px -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:#1f2328;padding:12px 12px 12px 28px}}
.track {{display:flex;align-items:center;height:52px}}
img,.blank {{width:40px;height:40px;border-radius:5px;margin-right:12px;background:#8882}}
.infos {{min-width:0}}
.name,.artist {{white-space:nowrap;text-overflow:ellipsis;overflow:hidden;line-height:20px}}
.name {{font-weight:600;font-size:16px}}
.artist {{color:#59636e}}
@media (prefers-color-scheme:dark) {{.list {{color:#f0f6fc}} .artist {{color:#9198a1}}}}
</style>
<foreignObject width="480" height="182">
<div xmlns="http://www.w3.org/1999/xhtml" class="list">{''.join(rows)}</div>
</foreignObject></svg>"""


def valid(path, service):
    try:
        root = ET.parse(path).getroot()
        if root.tag != "{http://www.w3.org/2000/svg}svg" or int(root.get("height", "0")) < 48:
            return False
        kind = {"spotify": "track", "steam": "media"}[service]
        return any("name" in e.get("class", "").split() and (e.text or "").strip()
                   for row in root.iter() if kind in row.get("class", "").split()
                   for e in row.iter())
    except (OSError, ValueError, ET.ParseError):
        return False


if __name__ == "__main__":
    if sys.argv[1] == "spotify":
        tracks = recent()
        print(f"Spotify returned {len(tracks)} distinct recent tracks")
        if tracks:
            Path("spotify.svg").write_text(render(tracks), encoding="utf8")
    else:
        for service, source in [("spotify", "spotify.svg"), ("steam", "/metrics_renders/steam.svg")]:
            if os.getenv(service.upper()) != "success":
                continue
            if valid(source, service):
                shutil.copyfile(source, f"cards/{service}.svg")
            else:
                print(f"::warning::{service} returned an empty or invalid card, keeping the last good one")
