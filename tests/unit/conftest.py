"""Make the add-on importable as the package ``sublender`` without Blender.

The repository root is the add-on package. Its ``__init__.py`` needs a real Blender (it loads the
bundled wheels and registers handlers), so a bare package module pointing at the repository is put
into ``sys.modules`` instead and submodules are imported from there.
"""
import os
import sys
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tests", "unit"))
sys.path.insert(0, ROOT)  # for "tests.fixtures"

import bpy_stub  # noqa: E402

bpy = bpy_stub.install()

if "sublender" not in sys.modules:
    package = types.ModuleType("sublender")
    package.__path__ = [ROOT]
    package.__file__ = os.path.join(ROOT, "__init__.py")
    sys.modules["sublender"] = package


@pytest.fixture
def fake_bpy():
    bpy.data.materials.clear()
    bpy.data.filepath = ""
    yield bpy
    bpy.data.materials.clear()
    bpy.data.filepath = ""
