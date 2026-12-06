"""Entry point executed by Blender: blender -b --factory-startup --python tests/blender/run_tests.py

Environment:
  SUBLENDER_ROOT       repository root (default: derived from this file)
  SUBLENDER_TEST_DEPS  folder with py7zr/xmltodict installed for Blender's Python
"""
import os
import sys
import tempfile
import traceback
import unittest

ROOT = os.environ.get("SUBLENDER_ROOT") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    import bpy
    import addon_utils

    print("Blender {} / Python {}".format(bpy.app.version_string, sys.version.split()[0]))
    deps = os.environ.get("SUBLENDER_TEST_DEPS")
    if deps:
        sys.path.insert(0, deps)

    # The add-on must be importable as "sublender", whatever the checkout folder is called;
    # "tests" gives access to the shared fixtures without putting the repository root on sys.path.
    link_dir = tempfile.mkdtemp(prefix="sublender_link_")
    os.symlink(ROOT, os.path.join(link_dir, "sublender"))
    os.symlink(os.path.join(ROOT, "tests"), os.path.join(link_dir, "tests"))
    sys.path.insert(0, link_dir)

    errors = []
    module = addon_utils.enable("sublender", default_set=True, handle_error=lambda ex: errors.append(ex))
    if module is None or errors:
        for ex in errors:
            traceback.print_exception(type(ex), ex, ex.__traceback__)
        print("Failed to enable the add-on")
        sys.exit(1)

    suite = unittest.defaultTestLoader.discover(
        os.path.join(link_dir, "tests", "blender"), pattern="test_*.py", top_level_dir=link_dir
    )
    result = unittest.TextTestRunner(verbosity=2, stream=sys.stdout).run(suite)
    sys.stdout.flush()
    sys.exit(0 if result.wasSuccessful() else 1)


main()
