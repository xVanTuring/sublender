import importlib
import os
import sys
import zipfile

import pytest

from sublender import wheels


def make_wheel(directory, filename, module_name, source="VALUE = 1\n"):
    path = os.path.join(directory, filename)
    dist = "-".join(filename.split("-")[:2])
    with zipfile.ZipFile(path, "w") as whl:
        whl.writestr(module_name + "/__init__.py", source)
        whl.writestr(dist + ".dist-info/METADATA", "Name: x\n")
    return path


def test_find_wheels_ignores_case_and_separators(tmp_path):
    make_wheel(str(tmp_path), "Brotli-1.1.0-cp311-cp311-macosx_11_0_arm64.whl", "brotli")
    make_wheel(str(tmp_path), "brotli-1.2.0-cp313-cp313-macosx_11_0_arm64.whl", "brotli")
    make_wheel(str(tmp_path), "pycryptodomex-3.20.0-cp35-abi3-macosx_11_0_arm64.whl", "Cryptodome")
    assert len(wheels.find_wheels("Brotli", str(tmp_path))) == 2
    assert len(wheels.find_wheels("brotli", str(tmp_path))) == 2
    assert len(wheels.find_wheels("PyCryptodomeX", str(tmp_path))) == 1
    assert len(wheels.find_wheels("", str(tmp_path))) == 3
    with pytest.raises(RuntimeError):
        wheels.wheel_filename("missing", str(tmp_path))


def test_dependencies_dir_is_per_python_version(tmp_path):
    folder = wheels.dependencies_dir(str(tmp_path))
    assert folder.endswith("py{}{}".format(*sys.version_info[:2]))


def test_load_wheels_skips_when_importable(tmp_path):
    # py7zr and xmltodict are installed in the test environment: no wheel needed at all
    wheels.load_wheels(wheel_dir=str(tmp_path), cache_root=str(tmp_path / "cache"))
    assert not (tmp_path / "cache").exists()


def test_load_wheels_unpacks_bundled_wheels(tmp_path, monkeypatch):
    wheel_dir = tmp_path / "wheels"
    wheel_dir.mkdir()
    make_wheel(str(wheel_dir), "fakemod_a-1.0-py3-none-any.whl", "sublender_fakemod_a")
    make_wheel(str(wheel_dir), "fakemod_b-2.0-py3-none-any.whl", "sublender_fakemod_b")
    make_wheel(str(wheel_dir), "platformdirs-4.1.0-py3-none-any.whl", "platformdirs_should_not_unpack")
    monkeypatch.setattr(wheels, "REQUIRED_MODULES", ("sublender_fakemod_a", "sublender_fakemod_b"))
    monkeypatch.setattr(sys, "path", list(sys.path))
    cache = tmp_path / "cache"
    wheels.load_wheels(wheel_dir=str(wheel_dir), cache_root=str(cache))
    deps = wheels.dependencies_dir(str(cache))
    assert os.path.isdir(os.path.join(deps, "sublender_fakemod_a"))
    assert not os.path.exists(os.path.join(deps, "platformdirs_should_not_unpack"))
    assert importlib.import_module("sublender_fakemod_b").VALUE == 1
    # A second load reuses the extracted files
    wheels.load_wheels(wheel_dir=str(wheel_dir), cache_root=str(cache))
    for name in ("sublender_fakemod_a", "sublender_fakemod_b"):
        sys.modules.pop(name, None)


def test_load_wheels_without_wheels_explains(tmp_path, monkeypatch):
    monkeypatch.setattr(wheels, "REQUIRED_MODULES", ("sublender_module_that_does_not_exist",))
    with pytest.raises(RuntimeError, match="dependencies are missing"):
        wheels.load_wheels(wheel_dir=str(tmp_path), cache_root=str(tmp_path / "cache"))
