import colorsys
import json
import os
from typing import Dict, List, Optional

LIBRARY_PATH = os.path.expanduser("~/.config/linux-wallpaperengine-gui/library.json")

# strip order + chip swatch
FAMILIES = {
    "red": "#e5484d", "orange": "#f08c3a", "brown": "#8b5a3c", "yellow": "#e8c547",
    "green": "#5bb974", "cyan": "#4cc3d9", "blue": "#5b8def", "purple": "#9b6cf0",
    "pink": "#ee6fb5", "white": "#f2f2f2", "grey": "#8a8a8a", "black": "#1a1a1a",
}

NEUTRAL = ("white", "grey", "black")


def hue(hexcolor: str) -> float:
    r, g, b = (int(hexcolor[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return colorsys.rgb_to_hls(r, g, b)[0]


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

    def color(self, wp_id: str) -> Optional[str]:
        # the desktop primary; neutral groups use the m3-content scheme
        c = self.entry(wp_id).get("color", {})
        if self.family(wp_id) in NEUTRAL and c.get("content"):
            return c["content"]
        return c.get("primary")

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
        if self.family(wp_id) in NEUTRAL:
            r, g, b = (int(c[i:i + 2], 16) for i in (1, 3, 5))
            return 2 - (r + g + b) / 765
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
        with open(self.path, encoding="utf-8") as f:
            data = json.load(f)
        data["wallpapers"] = self._walls
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, self.path)
