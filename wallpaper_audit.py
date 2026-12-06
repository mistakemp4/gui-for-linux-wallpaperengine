#!/usr/bin/env python3
"""Refresh library.json: frames, theme colors, Steam tags. Hand tags/folders are kept."""
import argparse
import colorsys
import hashlib
import json
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

HOME = Path.home()
WORKSHOP = HOME / ".local/share/Steam/steamapps/workshop/content/431960"
GUI_CONFIG = HOME / ".config/linux-wallpaperengine-gui/config.json"
LIBRARY = HOME / ".config/linux-wallpaperengine-gui/library.json"
# same frames as wallpaperengine-theme-sync.sh, so the colors match the desktop
FRAME_DIR = HOME / "Pictures/WallPapers"
STEAM_API = "https://api.steampowered.com/ISteamRemoteStorage/GetPublishedFileDetails/v1/"
STEAM_SKIP = {"Wallpaper", "Approved", "Everyone", "Scene", "Video", "Web", "Application", "Preset"}


def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return default


def project(wid):
    return load_json(WORKSHOP / wid / "project.json", {})


def prop_string(wid):
    # matches current_props() in the sync script: sorted name=value pairs
    props = load_json(GUI_CONFIG, {}).get("wallpaperProperties", {}).get(wid, {})
    pairs = []
    for name, value in props.items():
        if isinstance(value, bool):
            value = int(value)
        pairs.append(f"{name}={value}")
    return " ".join(sorted(pairs))


def frame_path(wid):
    props = prop_string(wid)
    tag = "-" + hashlib.md5(props.encode()).hexdigest()[:8] if props else ""
    return FRAME_DIR / f"we-{wid}{tag}-hd.jpg"


def image_width(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True)
    try:
        return int(out.stdout.strip() or 0)
    except ValueError:
        return 0


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=False)


def screen_size():
    out = subprocess.run(["niri", "msg", "-j", "outputs"], capture_output=True, text=True)
    o = next(iter(json.loads(out.stdout).values()))
    m = o["modes"][o["current_mode"]]
    return f"{m['width']}x{m['height']}"


def is_flat(path):
    # black/grey captures come from intro fades or scenes the engine can't draw
    out = subprocess.run(["magick", str(path), "-format", "%[fx:standard_deviation]", "info:"],
                         capture_output=True, text=True)
    try:
        return float(out.stdout) < 0.02
    except ValueError:
        return True


def capture_scene(wid, out, size, delay=60):
    png = out.with_suffix(".capture.png")
    cmd = ["linux-wallpaperengine", "--window", f"0x0x{size}", "--silent",
           "--screenshot", str(png), "--screenshot-delay", str(delay)]
    for p in prop_string(wid).split():
        cmd += ["--set-property", p]
    proc = subprocess.Popen(cmd + [wid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    last = None
    for _ in range(60 + delay // 10):
        if proc.poll() is not None:
            break
        if png.exists() and png.stat().st_size:
            if png.stat().st_size == last:
                break
            last = png.stat().st_size
        time.sleep(0.5)
    proc.terminate()
    proc.wait()
    if png.exists() and png.stat().st_size:
        ffmpeg("-i", str(png), "-q:v", "2", "-update", "1", str(out))
    png.unlink(missing_ok=True)


def ensure_frame(wid, size):
    out = frame_path(wid)
    if out.exists() and image_width(out) >= 1000 and not is_flat(out):
        return out
    pj = project(wid)
    kind = str(pj.get("type", "")).lower()
    item = WORKSHOP / wid
    if kind == "video" and pj.get("file") and (item / pj["file"]).is_file():
        ffmpeg("-ss", "5", "-i", str(item / pj["file"]), "-frames:v", "1", "-q:v", "2", "-update", "1", str(out))
        if not out.exists() or not out.stat().st_size:
            ffmpeg("-ss", "0", "-i", str(item / pj["file"]), "-frames:v", "1", "-q:v", "2", "-update", "1", str(out))
    elif kind == "scene":
        capture_scene(wid, out, size)
        if out.exists() and is_flat(out):
            capture_scene(wid, out, size, delay=300)
    if out.exists() and out.stat().st_size and is_flat(out):
        out.unlink()
    if (not out.exists() or not out.stat().st_size) and pj.get("preview") and (item / pj["preview"]).is_file():
        ffmpeg("-i", str(item / pj["preview"]), "-frames:v", "1", "-update", "1", str(out))
    return out if out.exists() and out.stat().st_size else None


def brightness(frame):
    out = subprocess.run(["magick", str(frame), "-resize", "200x200", "-colorspace", "Gray",
                          "-format", "%[fx:mean]", "info:"], capture_output=True, text=True)
    return float(out.stdout)


def color_family(source, primary, light):
    # how it looks: source = image seed color, light = mean frame brightness
    r, g, b = (int(source[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    if light < 0.12 and s < 0.5:
        return "black"
    if light > 0.85 and s < 0.3:
        return "white"
    if s < 0.25:
        return "grey"
    if 10 <= h * 360 <= 45 and s < 0.5 and l < 0.6:
        return "brown"
    # otherwise the desktop color
    deg = colorsys.rgb_to_hls(*(int(primary[i:i + 2], 16) / 255 for i in (1, 3, 5)))[0] * 360
    for limit, name in ((15, "red"), (45, "orange"), (70, "yellow"), (160, "green"),
                        (200, "cyan"), (255, "blue"), (290, "purple"), (340, "pink")):
        if deg < limit:
            return name
    return "red"


def palette(frame, scheme="vibrant"):
    out = subprocess.run(["noctalia", "theme", str(frame), "--scheme", scheme, "--dark"],
                         capture_output=True, text=True)
    p = json.loads(out.stdout)
    return p.get("dark", p)


def steam_tags(ids):
    data = {"itemcount": len(ids)}
    data.update({f"publishedfileids[{i}]": wid for i, wid in enumerate(ids)})
    req = urllib.request.Request(STEAM_API, urllib.parse.urlencode(data).encode())
    with urllib.request.urlopen(req, timeout=30) as resp:
        details = json.load(resp)["response"]["publishedfiledetails"]
    return {d["publishedfileid"]: [t["tag"] for t in d.get("tags", []) if t["tag"] not in STEAM_SKIP]
            for d in details if d.get("result") == 1}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("ids", nargs="*", help="only these workshop ids (default: all)")
    ap.add_argument("--no-steam", action="store_true", help="skip the Steam tag fetch")
    ap.add_argument("--recolor", action="store_true", help="recompute colors even if present")
    args = ap.parse_args()

    installed = sorted(p.name for p in WORKSHOP.iterdir() if (p / "project.json").exists())
    ids = [i for i in args.ids if i in installed] if args.ids else installed
    lib = load_json(LIBRARY, {"wallpapers": {}})
    walls = lib.setdefault("wallpapers", {})
    steam = {} if args.no_steam else steam_tags(ids)
    size = screen_size()

    for wid in ids:
        entry = walls.setdefault(wid, {"tags": [], "folder": ""})
        entry["title"] = project(wid).get("title", "")
        if wid in steam:
            entry["steam_tags"] = steam[wid]
        old = entry.get("color", {})
        if args.recolor or old.get("frame") != frame_path(wid).name:
            frame = ensure_frame(wid, size)
            if frame:
                pal = palette(frame)
                fam = color_family(pal["source_color"], pal["primary"], brightness(frame))
                # sync script uses m3-content for white/grey/black groups
                entry["color"] = {"primary": pal["primary"],
                                  "content": palette(frame, "m3-content")["primary"],
                                  "source": pal["source_color"], "family": fam, "frame": frame.name}
            else:
                print(f"{wid}: no frame", file=sys.stderr)
        print(wid, entry.get("color", {}).get("primary", "-"), entry["title"][:50], flush=True)

    lib["audited"] = date.today().isoformat()
    LIBRARY.write_text(json.dumps(lib, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
