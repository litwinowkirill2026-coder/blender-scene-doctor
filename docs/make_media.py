"""Build a deliberately messy scene and write the HTML report used in the README.

    python docs/make_media.py <out_dir>        (with the `bpy` module from PyPI)
"""
import importlib.util
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO, "docs")
sys.path.insert(0, os.path.join(REPO, "tests"))

import bpy  # noqa: E402
from test_scene_doctor import build_broken_scene, load  # noqa: E402

mod = load()
mod.register()
scene = build_broken_scene(bpy)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "product_shot.blend"))
bpy.ops.scene_doctor.html(filepath=os.path.join(OUT, "report_before.html"), open_after=False)
bpy.ops.scene_doctor.fix_all()
bpy.ops.scene_doctor.html(filepath=os.path.join(OUT, "report_after.html"), open_after=False)
os.remove(os.path.join(OUT, "product_shot.blend"))
print("DONE")
