import colorsys
import json
import os
import subprocess
import tempfile
from typing import Dict, List, Optional

LIBRARY_PATH = os.path.expanduser("~/.config/linux-wallpaperengine-gui/library.json")
FRAME_DIR = os.path.expanduser("~/Pictures/WallPapers")
PALETTE_DIR = os.path.expanduser("~/.config/noctalia/palettes")

# strip order + chip swatch
FAMILIES = {
    "red": "#e5484d", "orange": "#f08c3a", "yellow": "#e8c547",
    "green": "#5bb974", "cyan": "#4cc3d9", "blue": "#5b8def", "purple": "#9b6cf0",
    "pink": "#ee6fb5", "white": "#f2f2f2", "grey": "#8a8a8a", "black": "#1a1a1a",
}

NEUTRAL = ("white", "grey", "black")


# upper hue bound (degrees) of each colored group
HUES = [(15, "red"), (45, "orange"), (70, "yellow"), (160, "green"), (200, "cyan"),
        (238, "blue"), (290, "purple"), (345, "pink"), (361, "red")]


def hls(hexcolor: str):
    r, g, b = (int(hexcolor[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return colorsys.rgb_to_hls(r, g, b)


def hue(hexcolor: str) -> float:
    return hls(hexcolor)[0]


def hue_family(hexcolor: str) -> str:
    deg = hue(hexcolor) * 360
    return next(name for limit, name in HUES if deg < limit)


def desktop_family(hexcolor: str) -> str:
    # group by the theme color itself
    rgb = [int(hexcolor[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    light = hls(hexcolor)[1]
    if max(rgb) - min(rgb) < 0.12:
        return "white" if light > 0.8 else "black" if light < 0.25 else "grey"
    return hue_family(hexcolor)


def hue_offset(hexcolor: str, family: str) -> float:
    # 0 at the group's middle hue, 1 at its edge
    bounds = [0] + [limit for limit, _ in HUES]
    spans = [(lo, hi) for (lo, hi), (_, name) in zip(zip(bounds, bounds[1:]), HUES) if name == family]
    deg = hue(hexcolor) * 360
    lo, hi = next(((lo, hi) for lo, hi in spans if lo <= deg < hi), spans[0])
    if family == "red":  # wraps 345..15
        return min(deg, 360 - deg) / 15
    return abs(deg - (lo + hi) / 2) / ((hi - lo) / 2)


def seed_color(frame: str, family: str) -> str:
    # most common clearly-colored pixel of that group in the frame
    out = subprocess.run(["magick", frame, "-resize", "300x300", "-colors", "24",
                          "-format", "%c\\n", "histogram:info:"], capture_output=True, text=True)
    best, best_score = FAMILIES[family], 0.0
    for line in out.stdout.splitlines():
        parts = line.split()
        if len(parts) < 3 or not parts[2].startswith("#"):
            continue
        count, hexc = int(parts[0].rstrip(":")), parts[2][:7].lower()
        rgb = [int(hexc[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        chroma = max(rgb) - min(rgb)
        if chroma < 0.15 or hue_family(hexc) != family:
            continue
        # rich colors near the middle of the group beat big pale or edge ones
        score = count * chroma ** 3 * (1 - 0.8 * hue_offset(hexc, family))
        if score > best_score:
            best, best_score = hexc, score
    return best


def write_palette(name: str, seed: str) -> Dict:
    # noctalia custom palette (format 2) generated from one seed color
    with tempfile.TemporaryDirectory() as tmp:
        img = os.path.join(tmp, "seed.png")
        subprocess.run(["magick", "-size", "64x64", f"xc:{seed}", img], check=True)
        out = subprocess.run(["noctalia", "theme", img, "--scheme", "vibrant", "--both"],
                             capture_output=True, text=True, check=True)
    gen = json.loads(out.stdout)
    roles = ["primary", "on_primary", "secondary", "on_secondary", "tertiary", "on_tertiary",
             "error", "on_error", "surface", "on_surface", "surface_container",
             "on_surface_variant", "outline_variant", "shadow", "hover", "on_hover"]
    pal = {"version": 2}
    for mode in ("dark", "light"):
        tokens = gen[mode]
        term = {"normal": {}, "bright": {}}
        for key, value in tokens.items():
            if not key.startswith("terminal_"):
                continue
            key = key[len("terminal_"):]
            group, _, color = key.partition("_")
            if group in ("normal", "bright"):
                term[group][color] = value
            else:
                term[key] = value
        pal[mode] = {r: tokens[r] for r in roles} | {"terminal": term}
    os.makedirs(PALETTE_DIR, exist_ok=True)
    with open(os.path.join(PALETTE_DIR, name + ".json"), "w", encoding="utf-8") as f:
        json.dump(pal, f, indent=2)
    return pal


class LibraryManager:
    # folders, tags, colors; filled by wallpaper_audit.py

    def __init__(self, path: str = LIBRARY_PATH):
        self.path = path
        self.load()

    def load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                self._walls: Dict = json.load(f).get("wallpapers", {})
        except (OSError, json.JSONDecodeError):
            self._walls = {}

    def entry(self, wp_id: str) -> Dict:
        return self._walls.get(wp_id, {})

    def folders(self, ids) -> List[str]:
        return sorted({self.folder(i) for i in ids} - {""})

    def folder(self, wp_id: str) -> str:
        return self.entry(wp_id).get("folder", "")

    def tags(self, wp_id: str) -> List[str]:
        return list(self.entry(wp_id).get("tags", []))

    def auto_color(self, wp_id: str) -> Optional[str]:
        c = self.entry(wp_id).get("color", {})
        return c.get("content") if c.get("scheme") == "m3-content" else c.get("primary")

    def color(self, wp_id: str) -> Optional[str]:
        # the desktop primary, as theme() sets it
        source, name = self.theme(wp_id, create=False)
        c = self.entry(wp_id).get("color", {})
        if source == "custom":
            try:
                with open(os.path.join(PALETTE_DIR, name + ".json"), encoding="utf-8") as f:
                    return json.load(f)["dark"]["primary"]
            except (OSError, ValueError, KeyError):
                pass
        return c.get("content") if name == "m3-content" else c.get("primary")

    def theme(self, wp_id: str, create: bool = True):
        # (palette source, name) for noctalia's color-scheme-set
        e = self.entry(wp_id)
        auto = self.auto_color(wp_id)
        pick = e.get("family")
        if pick in NEUTRAL:
            return "wallpaper", "m3-content"
        if not pick or not auto or desktop_family(auto) == pick:
            return "wallpaper", e.get("color", {}).get("scheme", "vibrant")
        name = f"we-{wp_id}-{pick}"
        if create and not os.path.exists(os.path.join(PALETTE_DIR, name + ".json")):
            write_palette(name, seed_color(os.path.join(FRAME_DIR, e["color"]["frame"]), pick))
        return "custom", name

    def auto_family(self, wp_id: str) -> Optional[str]:
        return self.entry(wp_id).get("color", {}).get("family")

    def family(self, wp_id: str) -> Optional[str]:
        # hand pick wins
        return self.entry(wp_id).get("family") or self.auto_family(wp_id)

    def color_key(self, wp_id: str) -> float:
        # rainbow from red, then neutrals light to dark
        c = self.color(wp_id)
        if not c:
            return 3
        if desktop_family(c) in NEUTRAL:
            return 2 - sum(hls(c)[1:2])
        return (hue(c) + 0.05) % 1

    def categorize(self, wp_id: str, folder: str, family: str, tags: List[str]):
        self.load()  # keep audit-tool changes
        e = self._walls.setdefault(wp_id, {})
        e["folder"] = folder.strip()
        e["tags"] = list(dict.fromkeys(t.strip().lower() for t in tags if t.strip()))
        if family:
            e["family"] = family
        else:
            e.pop("family", None)
        self.theme(wp_id)  # make the picked palette now
        with open(self.path, encoding="utf-8") as f:
            data = json.load(f)
        data["wallpapers"] = self._walls
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, self.path)
