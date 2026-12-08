"""Pack the add-on for the Python version of the running interpreter.

Two packages are written into ``dist/``:

* ``sublender-<blender range>-<platform>.zip``: legacy add-on (``bl_info``), files under ``sublender/``.
  Install it with Preferences > Add-ons > Install from Disk.
* ``sublender-extension-<blender range>-<platform>.zip`` (Python 3.11+ only): Blender 4.2+ extension,
  ``blender_manifest.toml`` lists the bundled wheels so Blender installs them.

Run it with the Python version of the target Blender (3.10: Blender 3.3-4.0, 3.11: 4.1-5.0, 3.13: 5.1+).
"""
import os
import pathlib
import platform
import re
import subprocess
import sys
import zipfile

import build_wheel

platform_name_alias = {"Windows": "win", "Linux": "linux", "Darwin": "macOS"}
# Python version -> (package label, extension blender_version_min, extension blender_version_max)
blender_matrix = {
    "310": ("blender3.3-4.0", None, None),
    "311": ("blender4.1-5.0", "4.2.0", "5.1.0"),
    "313": ("blender5.1+", "5.1.0", None),
}
extension_platforms = {
    ("Windows", "AMD64"): "windows-x64",
    ("Windows", "ARM64"): "windows-arm64",
    ("Linux", "x86_64"): "linux-x64",
    ("Linux", "aarch64"): "linux-arm64",
    ("Darwin", "arm64"): "macos-arm64",
    ("Darwin", "x86_64"): "macos-x64",
}

project_path = pathlib.Path(__file__).parent.parent.absolute()


def git_archive(output_file: str, prefix: str):
    cmd = ["git", "archive", "--format", "zip", "--output", output_file, "HEAD"]
    if prefix:
        cmd += ["--prefix", prefix]
    subprocess.run(cmd, cwd=project_path, check=True)


def list_wheels(wheel_dir: pathlib.Path):
    return sorted(str(wheel_dir.joinpath(x)) for x in os.listdir(wheel_dir) if x.endswith(".whl"))


def do_pack(wheel_dir: pathlib.Path, dist_path: pathlib.Path, blender_version: str, platform_key: str):
    packing_file = str(dist_path.joinpath(f"sublender-{blender_version}-{platform_key}.zip"))
    print(f"Packing {packing_file}")
    git_archive(packing_file, "sublender/")
    with zipfile.ZipFile(packing_file, "a") as zfile:
        for wheel in list_wheels(wheel_dir):
            zfile.write(wheel, f"sublender/wheels/{os.path.basename(wheel)}")
    return packing_file


def build_manifest(manifest: str, wheels, version_min, version_max, ext_platform) -> str:
    manifest = re.sub(r'(?m)^blender_version_min\s*=.*$', f'blender_version_min = "{version_min}"', manifest)
    extra = []
    if version_max:
        extra.append(f'blender_version_max = "{version_max}"')
    if ext_platform:
        extra.append(f'platforms = ["{ext_platform}"]')
    wheel_list = ",\n".join(f'  "./wheels/{os.path.basename(w)}"' for w in wheels)
    extra.append(f"wheels = [\n{wheel_list},\n]")
    # Top level keys must come before the first table ([permissions])
    head, sep, tail = manifest.partition("\n[")
    return head.rstrip() + "\n" + "\n".join(extra) + "\n" + sep + tail


def do_pack_extension(wheel_dir, dist_path, blender_version, platform_key, version_min, version_max):
    packing_file = str(dist_path.joinpath(f"sublender-extension-{blender_version}-{platform_key}.zip"))
    print(f"Packing {packing_file}")
    tmp_file = packing_file + ".tmp"
    git_archive(tmp_file, "")
    wheels = list_wheels(wheel_dir)
    ext_platform = extension_platforms.get((platform.system(), platform.machine()))
    with zipfile.ZipFile(tmp_file, "r") as src, zipfile.ZipFile(packing_file, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "blender_manifest.toml":
                data = build_manifest(data.decode("utf-8"), wheels, version_min, version_max, ext_platform).encode(
                    "utf-8"
                )
            dst.writestr(item, data)
        for wheel in wheels:
            dst.write(wheel, f"wheels/{os.path.basename(wheel)}")
    os.remove(tmp_file)
    return packing_file


def main():
    wheel_dir = project_path.joinpath("wheels")
    dist_path = project_path.joinpath("dist")
    print(f"Project is located at {str(project_path)}")
    dist_path.mkdir(exist_ok=True)

    assert platform.system() in platform_name_alias
    platform_key = f"{platform_name_alias[platform.system()]}_{platform.machine()}"
    python_code = f"{sys.version_info.major}{sys.version_info.minor}"
    assert python_code in blender_matrix, f"Python {python_code} doesn't match any Blender version"
    blender_version, version_min, version_max = blender_matrix[python_code]

    # Wheels of an earlier build (other pins or Python version) must not end up in the package
    for old_wheel in wheel_dir.glob("*.whl"):
        old_wheel.unlink()
    build_wheel.download_all(str(wheel_dir))
    output_file = do_pack(wheel_dir, dist_path, blender_version, platform_key)
    print(f"Output file located at {output_file}")
    if version_min is not None:
        output_file = do_pack_extension(wheel_dir, dist_path, blender_version, platform_key, version_min, version_max)
        print(f"Output file located at {output_file}")


if __name__ == "__main__":
    main()
