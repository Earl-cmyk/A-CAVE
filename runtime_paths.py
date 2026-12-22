"""Runtime paths for source runs and packaged A-CAVE installations."""

import os
import shutil
import sys
from pathlib import Path


MODULE_ROOT = Path(__file__).resolve().parent
IS_FROZEN = bool(getattr(sys, "frozen", False))
if IS_FROZEN:
    ROOT = Path(
        os.environ.get(
            "LOCALAPPDATA",
            Path.home() / "AppData" / "Local",
        )
    ) / "A-CAVE"
    RESOURCE_ROOT = Path(getattr(sys, "_MEIPASS", MODULE_ROOT))
else:
    ROOT = MODULE_ROOT
    RESOURCE_ROOT = MODULE_ROOT

ICON_FILE = RESOURCE_ROOT / "assets" / "acave.ico"


def seed_user_data(target_root, bundled_root):
    """Copy bundled data into the writable profile folder without replacing user files."""
    bundled_data = bundled_root / "data"
    if not bundled_data.is_dir():
        raise FileNotFoundError(f"Bundled A-CAVE data directory is missing: {bundled_data}")

    for source in bundled_data.rglob("*"):
        if not source.is_file():
            continue
        destination = target_root / source.relative_to(bundled_root)
        if not destination.exists():
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)

    bundled_demo = bundled_root / "sample_data.csv"
    if bundled_demo.is_file():
        demo_destination = target_root / bundled_demo.name
        if not demo_destination.exists():
            shutil.copy2(bundled_demo, demo_destination)


def initialize_user_data():
    if IS_FROZEN:
        seed_user_data(ROOT, RESOURCE_ROOT)
