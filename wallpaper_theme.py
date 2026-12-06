#!/usr/bin/env python3
"""Print noctalia's palette source + name for a wallpaper id (used by wallpaperengine-theme-sync.sh)."""
import sys

from py_GUI.core.library import LibraryManager

print(*LibraryManager().theme(sys.argv[1]))
