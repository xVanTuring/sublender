# Sublender
Sublender is a tool for blender loading sbsar file.

![Cover text](doc/images/cover.jpg)
## Features
1. import sbsar files
2. parameters turning directly inside Blender
3. workflow & material generation
4. live update
5. works in Windows, Linux, macOS
## Some Example And Screenshot
![example](doc/images/example.jpg)

## Support Version
* Blender 3.3 LTS and newer (tested with 3.3, 3.6, 4.2, 4.5, 5.0 and 5.3)
* Blender 4.2+: install either the legacy add-on package or the extension package

## Development
```bash
bash scripts/setup_dev.sh                 # create .venv with the dev dependencies (needs uv)
.venv/bin/python -m pytest                # unit tests, no Blender needed
bash scripts/run_blender_tests.sh 4.2 5.3 # download Blender builds into .cache/ and run tests/blender
bash scripts/run_sbsrender_tests.sh       # also render with the real sbsrender (needs Substance 3D Designer)
bash scripts/run_blender_dev.sh 5.3       # open Blender with the add-on of this checkout for manual testing
```
