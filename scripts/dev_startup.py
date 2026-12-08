"""Executed by scripts/run_blender_dev.sh: blender --python scripts/dev_startup.py

Makes the dependencies importable, enables the add-on from the checkout and points the
preferences at the local sbsrender, the Integration Tools and a library folder inside .cache.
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
    sre_path = os.environ.get("SUBLENDER_SRE_PATH")
    if sre_path:
        prefs.sre_path = sre_path
    library = os.environ.get("SUBLENDER_DEV_LIBRARY")
    if library:
        prefs.library_path = library
    print("sublender enabled, renderer:", prefs.render_backend, "sbsrender:", prefs.sbs_render,
          "Integration Tools:", prefs.sre_path, "library:", prefs.library_path)
