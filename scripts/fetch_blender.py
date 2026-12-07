"""Download a Blender release into .cache/blender and extract it (no system installation).

Usage: python scripts/fetch_blender.py 4.2          # latest 4.2.x
       python scripts/fetch_blender.py 4.2.3        # exact version
Prints a JSON object with "version", "blender" (executable) and "python" (bundled interpreter).
Works with Python 3.9+ (the macOS system Python).
"""
import argparse
import glob
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile

RELEASE_URL = "https://download.blender.org/release/Blender{major_minor}/"
PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CACHE = os.path.join(PROJECT_DIR, ".cache", "blender")


def platform_suffix():
    system, machine = platform.system(), platform.machine().lower()
    if system == "Darwin":
        return ("macos-arm64" if machine == "arm64" else "macos-x64"), "dmg"
    if system == "Linux":
        return ("linux-arm64" if machine in ("aarch64", "arm64") else "linux-x64"), "tar.xz"
    if system == "Windows":
        return ("windows-arm64" if machine == "arm64" else "windows-x64"), "zip"
    raise SystemExit("Unsupported platform: {} {}".format(system, machine))


def _get(url):
    request = urllib.request.Request(url, headers={"User-Agent": "sublender-tests"})
    return urllib.request.urlopen(request, timeout=60)


def resolve_version(version, suffix, ext):
    parts = version.split(".")
    major_minor = ".".join(parts[:2])
    url = RELEASE_URL.format(major_minor=major_minor)
    with _get(url) as response:
        listing = response.read().decode("utf-8", errors="replace")
    pattern = r'href="(blender-({})\.(\d+)-{}\.{})"'.format(
        re.escape(major_minor), re.escape(suffix), re.escape(ext)
    )
    candidates = []
    for filename, _, patch in re.findall(pattern, listing):
        full = "{}.{}".format(major_minor, patch)
        if len(parts) > 2 and full != version:
            continue
        candidates.append((int(patch), full, filename))
    if not candidates:
        raise SystemExit("No Blender {} build for {} found at {}".format(version, suffix, url))
    _, full, filename = max(candidates)
    return full, url + filename


def download(url, target):
    if os.path.exists(target):
        return
    os.makedirs(os.path.dirname(target), exist_ok=True)
    partial = target + ".part"
    sys.stderr.write("Downloading {}\n".format(url))
    with _get(url) as response, open(partial, "wb") as f:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if total:
                sys.stderr.write("\r  {:5.1f}%".format(done * 100.0 / total))
    sys.stderr.write("\n")
    os.replace(partial, target)


def extract(archive, ext, target_dir):
    tmp_dir = tempfile.mkdtemp(prefix="blender_extract_", dir=os.path.dirname(target_dir))
    try:
        if ext == "dmg":
            mount_point = os.path.join(tmp_dir, "mnt")
            os.makedirs(mount_point)
            subprocess.check_call(
                ["hdiutil", "attach", "-nobrowse", "-readonly", "-quiet", "-mountpoint", mount_point, archive]
            )
            try:
                os.makedirs(os.path.join(tmp_dir, "out"))
                # ditto keeps the code signature intact
                subprocess.check_call(
                    ["ditto", os.path.join(mount_point, "Blender.app"), os.path.join(tmp_dir, "out", "Blender.app")]
                )
            finally:
                subprocess.call(["hdiutil", "detach", "-quiet", mount_point])
            source = os.path.join(tmp_dir, "out")
        elif ext == "tar.xz":
            with tarfile.open(archive) as tar:
                tar.extractall(tmp_dir)
            source = glob.glob(os.path.join(tmp_dir, "blender-*"))[0]
        else:
            with zipfile.ZipFile(archive) as zf:
                zf.extractall(tmp_dir)
            source = glob.glob(os.path.join(tmp_dir, "blender-*"))[0]
        shutil.move(source, target_dir)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def find_paths(target_dir, version):
    major_minor = ".".join(version.split(".")[:2])
    system = platform.system()
    if system == "Darwin":
        blender = os.path.join(target_dir, "Blender.app", "Contents", "MacOS", "Blender")
        resources = os.path.join(target_dir, "Blender.app", "Contents", "Resources", major_minor)
    elif system == "Windows":
        blender = os.path.join(target_dir, "blender.exe")
        resources = os.path.join(target_dir, major_minor)
    else:
        blender = os.path.join(target_dir, "blender")
        resources = os.path.join(target_dir, major_minor)
    pattern = "python.exe" if system == "Windows" else "python3.[0-9]*"
    pythons = sorted(glob.glob(os.path.join(resources, "python", "bin", pattern)))
    if not os.path.exists(blender) or not pythons:
        raise SystemExit("Blender {} in {} looks incomplete".format(version, target_dir))
    return blender, pythons[0]


def fetch(version, cache_dir=DEFAULT_CACHE):
    suffix, ext = platform_suffix()
    installed = sorted(glob.glob(os.path.join(cache_dir, "blender-{}*-{}".format(version, suffix))))
    if len(version.split(".")) > 2:
        installed = [p for p in installed if os.path.basename(p) == "blender-{}-{}".format(version, suffix)]
    if installed:
        target_dir = installed[-1]
        full = os.path.basename(target_dir)[len("blender-"):-len(suffix) - 1]
    else:
        full, url = resolve_version(version, suffix, ext)
        archive = os.path.join(cache_dir, "downloads", url.rsplit("/", 1)[1])
        download(url, archive)
        target_dir = os.path.join(cache_dir, "blender-{}-{}".format(full, suffix))
        extract(archive, ext, target_dir)
        os.remove(archive)
    blender, python = find_paths(target_dir, full)
    return {"version": full, "blender": blender, "python": python}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("version", help="Blender version, e.g. 4.2 or 4.2.3")
    parser.add_argument("--cache-dir", default=os.environ.get("SUBLENDER_BLENDER_CACHE", DEFAULT_CACHE))
    args = parser.parse_args()
    print(json.dumps(fetch(args.version, args.cache_dir)))


if __name__ == "__main__":
    main()
