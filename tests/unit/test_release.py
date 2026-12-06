import os
import sys

import pytest

tomllib = pytest.importorskip("tomllib")  # Python 3.11+

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import release  # noqa: E402


@pytest.fixture(scope="module")
def manifest_text():
    with open(os.path.join(ROOT, "blender_manifest.toml"), encoding="utf-8") as f:
        return f.read()


def test_manifest_is_valid(manifest_text):
    manifest = tomllib.loads(manifest_text)
    assert manifest["id"] == "sublender"
    assert manifest["type"] == "add-on"
    assert len(manifest["tagline"]) <= 64
    assert not manifest["tagline"].endswith((".", "!", "?"))
    for description in manifest["permissions"].values():
        assert len(description) <= 64 and not description.endswith(".")


def test_manifest_version_matches_bl_info(manifest_text):
    import ast

    with open(os.path.join(ROOT, "__init__.py"), encoding="utf-8") as f:
        module = ast.parse(f.read())
    bl_info = next(
        ast.literal_eval(node.value)
        for node in module.body
        if isinstance(node, ast.Assign) and node.targets[0].id == "bl_info"
    )
    version = ".".join(map(str, bl_info["version"]))
    assert tomllib.loads(manifest_text)["version"] == version
    assert bl_info["blender"] == (3, 3, 0)


def test_build_manifest_adds_wheels_and_range(manifest_text):
    text = release.build_manifest(
        manifest_text,
        ["/x/wheels/py7zr-0.20.8-py3-none-any.whl", "/x/wheels/brotli-1.1.0-cp311-cp311-linux_x86_64.whl"],
        "4.2.0",
        "5.1.0",
        "linux-x64",
    )
    manifest = tomllib.loads(text)
    assert manifest["wheels"] == [
        "./wheels/py7zr-0.20.8-py3-none-any.whl",
        "./wheels/brotli-1.1.0-cp311-cp311-linux_x86_64.whl",
    ]
    assert manifest["blender_version_min"] == "4.2.0"
    assert manifest["blender_version_max"] == "5.1.0"
    assert manifest["platforms"] == ["linux-x64"]
    assert "files" in manifest["permissions"]


def test_every_blender_python_has_a_package():
    assert set(release.blender_matrix) == {"310", "311", "313"}
