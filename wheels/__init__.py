# ##### BEGIN GPL LICENSE BLOCK #####
#
#  This program is free software; you can redistribute it and/or
#  modify it under the terms of the GNU General Public License
#  as published by the Free Software Foundation; either version 2
#  of the License, or (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with this program; if not, write to the Free Software Foundation,
#  Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301, USA.
#
# ##### END GPL LICENSE BLOCK #####

"""External dependencies loader.

The release package ships the wheels of py7zr, xmltodict and their dependencies in this folder.
Pure python wheels could be imported from the zip directly, but some dependencies of py7zr contain
compiled modules, so every wheel is extracted into a per Python version folder of the user cache
directory. Packages that can already be imported (installed by Blender for an extension, or into
the development environment) are used directly.
"""

import glob
import importlib
import logging
import os.path
import re
import sys
import zipfile

my_dir = os.path.dirname(os.path.abspath(__file__))
log = logging.getLogger(__name__)

REQUIRED_MODULES = ("py7zr", "xmltodict")


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "_", name).lower()


def wheel_dist_info_folder_name(whl_filepath: str):
    assert whl_filepath.endswith(".whl")
    name_chunk = os.path.basename(whl_filepath).split("-")
    return f"{name_chunk[0]}-{name_chunk[1]}.dist-info"


def find_wheels(fname_prefix: str = "", wheel_dir: str = my_dir) -> list:
    """Wheels whose distribution name matches ``fname_prefix``, ignoring case and ``-``/``_``/``.``
    (newer tools write normalized lower case file names, e.g. ``brotli-1.2.0-...whl``)."""
    wheels = glob.glob(os.path.join(wheel_dir, "*.whl"))
    if fname_prefix:
        wanted = _normalize(fname_prefix)
        wheels = [w for w in wheels if _normalize(os.path.basename(w).split("-")[0]) == wanted]
    return wheels


def wheel_filename(fname_prefix: str, wheel_dir: str = my_dir) -> str:
    wheels = find_wheels(fname_prefix, wheel_dir)
    if not wheels:
        raise RuntimeError("Unable to find wheel %s in %r" % (fname_prefix, wheel_dir))
    # If there are multiple wheels that match, load the last-modified one.
    wheels.sort(key=lambda filename: os.stat(filename).st_mtime)
    return wheels[-1]


def can_import(module_name: str) -> bool:
    try:
        importlib.import_module(module_name)
    except ImportError as ex:
        log.debug("Unable to import %s directly: %s", module_name, ex)
        return False
    return True


def dependencies_dir(cache_root: str) -> str:
    # Compiled modules only work with the Python version they were built for,
    # different Blender versions must not share the extracted files.
    return os.path.join(
        cache_root, "dependencies", "py{}{}".format(sys.version_info.major, sys.version_info.minor)
    )


def unpack_wheel(wheel_file: str, dep_unzip_folder: str):
    target_dir = os.path.join(dep_unzip_folder, wheel_dist_info_folder_name(wheel_file))
    if os.path.exists(target_dir):
        log.debug("Wheel %s is already unpacked", os.path.basename(wheel_file))
        return
    with zipfile.ZipFile(wheel_file, "r") as whl:
        whl.extractall(dep_unzip_folder)
    log.debug("Unpacked wheel %s", os.path.basename(wheel_file))


def _cache_root() -> str:
    try:
        import platformdirs
    except ImportError:
        sys.path.append(wheel_filename("platformdirs"))
        import platformdirs
    return platformdirs.user_cache_dir("Sublender", ensure_exists=True)


def load_wheels(wheel_dir: str = my_dir, cache_root: str | None = None):
    if all(can_import(name) for name in REQUIRED_MODULES):
        return
    wheels = [
        w for w in find_wheels(wheel_dir=wheel_dir)
        if _normalize(os.path.basename(w).split("-")[0]) != "platformdirs"
    ]
    if not wheels:
        raise RuntimeError(
            "Sublender dependencies are missing: no wheel found in %r, "
            "please install a release package of Sublender" % wheel_dir
        )
    deps_folder = dependencies_dir(cache_root or _cache_root())
    os.makedirs(deps_folder, exist_ok=True)
    for wheel_file in wheels:
        unpack_wheel(wheel_file, deps_folder)
    if deps_folder not in sys.path:
        sys.path.append(deps_folder)
    importlib.invalidate_caches()
    for name in REQUIRED_MODULES:
        module = importlib.import_module(name)
        log.debug("Loaded %s from %s", name, module.__file__)


if __name__ == "__main__":
    load_wheels()
