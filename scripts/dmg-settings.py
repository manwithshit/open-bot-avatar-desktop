"""Finder presentation for the two-item, drag-to-install disk image."""
from pathlib import Path

app = Path(defines["app"])
assets = Path(defines["assets"])
format = "UDZO"
filesystem = "HFS+"
files = [str(app)]
symlinks = {"Applications": "/Applications"}
icon = str(app / "Contents/Resources/AppIcon.icns")
background = str(assets / "background.tiff")
hide = [".background.tiff", ".VolumeIcon.icns"]
window_rect = ((180, 140), (620, 382))
default_view = "icon-view"
show_toolbar = show_status_bar = show_pathbar = show_sidebar = False
icon_size = 96
text_size = 14
# Keep the artwork outside the initial viewport even when Finder shows hidden files.
icon_locations = {
    app.name: (149, 197),
    "Applications": (471, 197),
    ".background.tiff": (149, 740),
    ".VolumeIcon.icns": (471, 740),
}
