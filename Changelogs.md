## 2.2.0
* render with the free Substance 3D Integration Tools (the engine of Adobe's Blender add-on), no Substance Designer
  needed: the package stays loaded and only the changed parameters are sent, changing a parameter renders about
  10 times faster than with sbsrender. Chosen automatically when installed (preferences: Renderer)
* support Blender 4.2 - 5.3: extension package (`blender_manifest.toml`), Python 3.13, EEVEE engine name,
  `displacement_method`, no dict access to properties (Blender 5.0)
* fix: slider range/step, toggle buttons and combo boxes were not parsed since 2.1 (combo boxes showed as numbers)
* fix: packages with a single combo item, output without channels or graph without inputs failed to load
* fix: visibleIf crashed the panel; `!=` in visibleIf expressions was broken
* fix: importing library presets failed, a duplicated package stopped all further library imports
* fix: unlocked output size sent the width as height; image inputs with relative paths
* fix: finished render/import operators kept running in the background
* fix: sbsrender could hang on a full output pipe; failed renders tried to load missing images
* fix: "Load Sbsar" for a missing package marked unrelated materials as missing
* fix: per graph workflow template was ignored when importing several graphs
* fix: assigning to a selected camera/light failed; dependencies broke with several Blender versions installed
* fix: live update did not render after changing a color (or any value edited in a popup)
* fix: a missing package re-selected in the panel stayed missing (relative "//" path)
* fix: library previews could use the maps of the previously imported material; failed sbsrender runs are reported
* fix: two renders of the same material could run at once and leave a stale texture
* fix: opening another file during a render kept sbsrender running and changed the new file
* fix: live update rendered the active material instead of the changed one; applying a preset rendered once per parameter
* fix: undo started several renders after switching scenes
* fix: textures of materials with long names were not reloaded (Blender before 5.0)
* fix: graph labels with characters not allowed in file names broke the library import
* fix: image inputs were saved into presets as relative paths
* removed the broken "check version" operator
* fix: textures of an unsaved file were stored with a relative path, broken once the file was saved
* default sbsrender path: Adobe Substance 3D Designer install locations
* live update now merges the changes made within "Seconds to wait for new render request"
* automated tests: unit tests and tests inside real Blender builds, run in CI
## 2.1.1
* packed with dependencies
## v1.0.5
* fix slider step
* remove packaged py7zr
## v1.0.4
* add sbsarlite as default support for parsing sublender
## v1.0.3
* fix: changing/applying workflow does not update the output state 
* add material parameters to panel
* add Hide Channels Group to Preferences 
## v1.0.2
* better new instance precess & auto assign texture to TexNode  
## v1.0.1
## v0.1.5
* update workflow template
* generated texture into same folder
* a simple workflow/render policy
* add operator to output panel
* support for sat 2018 & simplify texture usage parsing
## v0.1.4
* add support for SAT 2019
## v0.1.3
* ux improvement for render engine support
* fix bugs: cancel tasks keep living in background
## v0.1.2
* add basic mapping node for predefined workflow
* add support for image input
* provide a better visibleIf support