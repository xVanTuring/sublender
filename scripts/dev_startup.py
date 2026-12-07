"""Executed by scripts/run_blender_dev.sh: blender --python scripts/dev_startup.py

Makes the dependencies importable, enables the add-on from the checkout and points the
preferences at the local sbsrender and a library folder inside .cache.
"""
import os
import sys

import addon_utils
import bpy

deps = os.environ.get("SUBLENDER_DEV_DEPS")
if deps and deps not in sys.path:
    sys.path.insert(0, deps)

module = addon_utils.enable("sublender", default_set=True)
if module is None:
    print("Failed to enable the add-on")
else:
    prefs = bpy.context.preferences.addons["sublender"].preferences
    sbsrender = os.environ.get("SUBLENDER_SBSRENDER")
    if sbsrender:
        prefs.sbs_render = sbsrender
    library = os.environ.get("SUBLENDER_DEV_LIBRARY")
    if library:
        prefs.library_path = library
    print("sublender enabled, sbsrender:", prefs.sbs_render, "library:", prefs.library_path)
