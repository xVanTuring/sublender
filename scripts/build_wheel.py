import sys
import os
import subprocess


def download_dep(dep_name: str, target_dir: str):
    args = [
        sys.executable,
        "-m",
        "pip",
        "wheel",
        dep_name,
        "-w",
        target_dir,
    ]
    subprocess.run(args, check=True)


# Same pins as requirement.txt. py7zr pulls in its own dependencies (pyppmd, pybcj, brotli, ...),
# all of them end up in wheels/. py7zr 1.x is required for Python 3.13 (Blender 5.1+): the
# dependencies of 0.20.x have no prebuilt wheels for it.
def read_requirements():
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "requirement.txt")
    with open(path, encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip() and not line.startswith("#")]


deps = read_requirements()


def download_all(wheel_dir: str):
    for dep in deps:
        download_dep(dep, wheel_dir)
