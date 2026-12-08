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

## Rendering
The textures are rendered by one of these, set in the add-on preferences ("Automatic" uses the Integration Tools when installed):
* **Substance 3D Integration Tools** (free): the engine of Adobe's
  [Substance 3D add-on for Blender](https://www.adobe.com/products/substance3d/plugins/substance-in-blender.html).
  Install it with Adobe's add-on or unzip it into the default folder shown in the preferences. It stays loaded
  between renders, so changing a parameter renders much faster.
* **sbsrender** of Substance 3D Designer or the Substance Automation Toolkit.

With the same engine type (the GPU engine by default) both render the same textures.

## Support Version
* Blender 3.3 LTS and newer (tested with 3.3, 3.6, 4.2, 4.5, 5.0 and 5.3)
* Blender 4.2+: install either the legacy add-on package or the extension package

## Development
```bash
bash scripts/setup_dev.sh                 # create .venv with the dev dependencies (needs uv)
.venv/bin/python -m pytest                # unit tests, no Blender needed
bash scripts/run_blender_tests.sh 4.2 5.3 # download Blender builds into .cache/ and run tests/blender
bash scripts/run_e2e_tests.sh             # render with the real sbsrender and/or Integration Tools
bash scripts/run_blender_dev.sh 5.3       # open Blender with the add-on of this checkout for manual testing
```
