import asyncio
import json
import logging
import os
import pathlib
import re
import shutil
from typing import List

import bpy
from bpy.props import StringProperty, BoolProperty
from bpy.utils import previews

from .. import async_loop, utils, parser, globalvar, consts, preference, property_group, formatting
from . import backend, sre_engine
from .sre_protocol import SreError

log = logging.getLogger(__name__)

default_usage_list = ["baseColor", "metallic", "roughness", "normal"]
# Neutral maps for the preview template when a graph has no output of that usage
default_usage_color = {
    "baseColor": (0.8, 0.8, 0.8, 1.0),
    "metallic": (0.0, 0.0, 0.0, 1.0),
    "roughness": (0.5, 0.5, 0.5, 1.0),
    "normal": (0.5, 0.5, 1.0, 1.0),
}

_preview_lock_instance: asyncio.Lock | None = None


def _preview_lock() -> asyncio.Lock:
    global _preview_lock_instance
    if _preview_lock_instance is None:
        _preview_lock_instance = asyncio.Lock()
    return _preview_lock_instance


def safe_folder_name(name: str) -> str:
    """``name`` usable as a single folder name on every platform."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return cleaned or "graph"


def write_flat_image(path: str, color, size: int = 4):
    """Write a small single color PNG."""
    image = bpy.data.images.new("sublender_flat_map", size, size, alpha=False)
    try:
        image.pixels[:] = list(color) * (size * size)
        image.filepath_raw = path
        image.file_format = "PNG"
        image.save()
    finally:
        bpy.data.images.remove(image)


def eevee_engine_id() -> str:
    """Identifier of the EEVEE render engine of the running Blender.

    It is ``BLENDER_EEVEE`` before 4.2 and since 5.0, ``BLENDER_EEVEE_NEXT`` from 4.2 to 4.5.
    """
    try:
        engines = {
            item.identifier
            for item in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items
        }
    except (AttributeError, KeyError):
        engines = set()
    if "BLENDER_EEVEE_NEXT" in engines:
        return "BLENDER_EEVEE_NEXT"
    if "BLENDER_EEVEE" in engines:
        return "BLENDER_EEVEE"
    # enum_items of the engine property may only list the registered engines, fall back to the version
    if (4, 2, 0) <= bpy.app.version < (5, 0, 0):
        return "BLENDER_EEVEE_NEXT"
    return "BLENDER_EEVEE"


def preset_inputs_to_dicts(preset_inputs) -> list:
    """Convert parsed preset inputs (dataclasses) into the json friendly format stored in the library."""
    values = []
    for p_input in preset_inputs:
        if isinstance(p_input, dict):
            values.append(p_input)
            continue
        values.append(
            {
                "identifier": p_input.identifier,
                "value": p_input.value,
                "type": int(p_input.type),
                "prop": p_input.prop,
            }
        )
    return values


def generate_cmd_list(
        context, target_dir: str, package_path, graph_url, preset_params=None
):
    param_list = ["render", "--input", package_path, "--input-graph", graph_url]
    preset_params = preset_params or []
    if not any(p["identifier"] == "$outputsize" for p in preset_params):
        # Previews are always 512x512, never the (possibly huge) default size of the package
        param_list.append("--set-value")
        param_list.append("$outputsize@9,9")
    if preset_params:
        for p in preset_params:
            is_image = p["type"] == parser.sbsarlite.SBSARTypeEnum.IMAGE
            if is_image:
                param_list.append("--set-entry")
            else:
                param_list.append("--set-value")
            param_list.append("{}@{}".format(p["identifier"], p["value"]))

    param_list.append("--output-path")
    pathlib.Path(target_dir).mkdir(parents=True, exist_ok=True)
    param_list.append(target_dir)

    from . import command_line

    preferences = preference.get_preferences()
    command_line.handle_render_engine(param_list, preferences)
    command_line.handle_memory(preferences.memory_budget, param_list)
    return param_list


class SublenderOTRenderPreviewAsync(
    async_loop.AsyncModalOperatorMixin, bpy.types.Operator
):
    bl_idname = "sublender.render_preview_async"
    bl_label = "Render Preview"
    bl_description = "Render Preview"
    preset_name: StringProperty(default="")
    library_uid: StringProperty(default="")
    engine: StringProperty(default="eevee")
    invert_normal: BoolProperty(default=False)
    cloth_template: BoolProperty(default=False)

    def invoke(self, context, event):
        return async_loop.AsyncModalOperatorMixin.invoke(self, context, event)

    async def render_map(self, cmd_list: List[str]) -> int:
        sbs_render_path = preference.get_preferences().sbs_render
        return await self.run_async(sbs_render_path, cmd_list)

    async def render_graph(
            self, package_path, param_list, pkg_url, is_preset=False, category="", preset_params=None
    ):
        package_info = globalvar.sbsar_dict.get(package_path)
        if package_info is None:
            from .. import sbsar_import

            package_info = await sbsar_import.load_sbsar_to_dict_async(package_path, self.report)
        if package_info is None:
            self.report({"ERROR"}, "Unable to load package {}".format(package_path))
            return None, None
        current_graph: parser.sbsarlite.SbsarGraphData | None = None
        build_list = []
        for graph in package_info.graphs:
            if graph.pkgUrl == pkg_url:
                current_graph = graph
                output_info = property_group.graph_output_parse(graph.outputs)
                output_usage_dict = output_info.usage
                for usage in output_usage_dict:
                    if usage in default_usage_list:
                        build_list.append((output_usage_dict[usage][0], usage))
                break
        if current_graph is None:
            self.report({"ERROR"}, "Graph {} is not found in {}".format(pkg_url, package_path))
            return None, None
        label = ""
        if not is_preset:
            label = current_graph.label
            if label == "":
                label = bpy.utils.escape_identifier(pkg_url).replace("://", "")
            # The key is also the folder of the material in the library
            uu_key = "{}_{}".format(safe_folder_name(label), package_info.asmuid)
            existed_material = globalvar.library["materials"].get(uu_key)
            if existed_material is not None:
                self.report({"WARNING"}, "Package has already been imported!")
                return None, None
        else:
            uu_key = self.library_uid

        # Every preview uses the same template folder and output file: one at a time
        async with _preview_lock():
            return await self._render_preview(
                package_path, param_list, pkg_url, is_preset, category, package_info, current_graph,
                build_list, label, uu_key, preset_params,
            )

    async def _render_preview(
            self, package_path, param_list, pkg_url, is_preset, category, package_info, current_graph,
            build_list, label, uu_key, preset_params=None,
    ):
        render_dir = get_sublender_library_render_dir()
        # The template loads these files: never let it pick up the maps of the previous material
        for usage in default_usage_list:
            stale = os.path.join(render_dir, usage + ".png")
            if os.path.exists(stale):
                os.remove(stale)
        if backend.active_backend(preference.get_preferences()) == backend.SRE:
            if not await self._render_maps_with_engine(
                    package_path, pkg_url, current_graph, preset_params, build_list, render_dir
            ):
                return None, None
        else:
            worker_list = []
            for output in build_list:
                per_output_cmd = param_list[:]
                per_output_cmd.append("--input-graph-output")
                per_output_cmd.append(output[0])
                per_output_cmd.append("--output-name")
                per_output_cmd.append(output[1])
                worker_list.append(self.render_map(per_output_cmd))

            return_codes = await asyncio.gather(*worker_list)
            if any(code != 0 for code in return_codes):
                self.report({"ERROR"}, "sbsrender failed to render the maps of {}".format(pkg_url))
                return None, None
        rendered = {output[1] for output in build_list}
        for usage in default_usage_list:
            if usage not in rendered:
                write_flat_image(os.path.join(render_dir, usage + ".png"), default_usage_color[usage])
        template_type = "cloth" if self.cloth_template else "shader_ball"
        blender_file = get_sublender_library_render_dir(template_file_name(template_type, self.invert_normal))

        sublender_preview_img_file = get_sublender_library_render_dir("out1.png")
        if os.path.exists(sublender_preview_img_file):
            # Never pick up the preview of the previous material if this rendering fails
            os.remove(sublender_preview_img_file)
        preview_cmd = [
            "-b",
            blender_file,
            "-o",
            get_sublender_library_render_dir("out#.png"),
            "-E",
            eevee_engine_id() if self.engine == "eevee" else "CYCLES",
            "-f",
            "1",
        ]
        await self.run_async(bpy.app.binary_path, preview_cmd)
        if not os.path.exists(sublender_preview_img_file):
            self.report({"ERROR"}, "Failed to render the preview of {}".format(pkg_url))
            return None, None
        if not is_preset:
            preview_folder = pathlib.Path(
                get_sublender_library_dir(), uu_key, "default"
            )
            preview_folder.mkdir(parents=True, exist_ok=True)
            copied_img = str(shutil.copy(
                sublender_preview_img_file, os.path.join(preview_folder, "preview.png")
            ))
            copied_sbsar = str(shutil.copy(package_path, str(preview_folder.parent.resolve())))
            globalvar.library["materials"][uu_key] = {
                "label": label,
                "sbsar_path": copied_sbsar,
                "preview": copied_img,
                "pkg_url": current_graph.pkgUrl,
                "ar_uid": package_info.asmuid,
                "category": category,
                "description": current_graph.description,
                "presets": {},
            }
        else:
            preview_folder = pathlib.Path(
                get_sublender_library_dir(), uu_key, self.preset_name
            )
            preview_folder.mkdir(parents=True, exist_ok=True)
            # shutil.copy returns a Path when given one, which can't be stored in json
            copied_img = str(
                shutil.copy(sublender_preview_img_file, str(preview_folder.joinpath("preview.png")))
            )
            if globalvar.preview_collections.get(copied_img) is not None:
                del globalvar.preview_collections[copied_img]
            globalvar.library["materials"].get(self.library_uid)["presets"][
                self.preset_name
            ]["preview"] = copied_img

        sync_library()
        generate_preview()
        return uu_key, current_graph

    async def _render_maps_with_engine(self, package_path, pkg_url, graph, preset_params, build_list, render_dir):
        """Render the maps of the preview with the Substance engine, ``build_list`` is (output, usage)."""
        preferences = preference.get_preferences()
        requests = {}
        for output_id, usage in build_list:
            requests.setdefault(output_id, sre_engine.OutputRequest(output_id, usage, "png", "8"))
        try:
            files = await sre_engine.get_session().render(
                backend.LIBRARY_INSTANCE, package_path, pkg_url, backend.preset_values(graph, preset_params),
                list(requests.values()), render_dir, backend.engine_config(preferences),
            )
        except SreError as e:
            self.report({"ERROR"}, "Failed to render the maps of {}: {}".format(pkg_url, e))
            return False
        for output_id, usage in build_list:
            path = files.get(output_id)
            if path is None:
                self.report({"ERROR"}, "Failed to render the maps of {}".format(pkg_url))
                return False
            target = os.path.join(render_dir, usage + ".png")
            if os.path.normpath(path) != os.path.normpath(target):
                # One output used for two usages
                shutil.copyfile(path, target)
        return True

    async def run_async(self, exec_path: str, cmd_list: List[str]) -> int:
        # Never PIPE stdout without reading it: the child blocks once the pipe buffer is full.
        process = await asyncio.create_subprocess_exec(
            exec_path, *cmd_list, stdout=asyncio.subprocess.DEVNULL
        )
        try:
            await process.wait()
        except asyncio.CancelledError:
            if process.returncode is None:
                process.kill()
            raise
        if process.returncode != 0:
            log.warning("%s exited with code %s", exec_path, process.returncode)
        return process.returncode

    async def async_execute(self, context):
        ensure_library()
        # start = datetime.datetime.now()
        target_dir = get_sublender_library_render_dir()
        if self.preset_name != "":
            material_info = globalvar.library["materials"].get(self.library_uid)
            package_path = material_info["sbsar_path"]
            preset_info = material_info["presets"][self.preset_name]
            preset_parameters = preset_info["values"]
            param_list = generate_cmd_list(
                context,
                target_dir,
                package_path,
                material_info["pkg_url"],
                preset_params=preset_parameters,
            )
            await self.render_graph(
                package_path, param_list, material_info["pkg_url"], is_preset=True,
                preset_params=preset_parameters,
            )
        else:
            if globalvar.consumer_started:
                return
            globalvar.consumer_started = True
            try:
                while not globalvar.queue.empty():
                    importing_graph_list = await globalvar.queue.get()
                    for importing_graph in importing_graph_list:
                        await self.import_graph_to_library(context, target_dir, importing_graph)
                    utils.refresh_panel(context)
            finally:
                # Must always be reset, otherwise no other package can be imported until restart
                globalvar.consumer_started = False

    async def import_graph_to_library(self, context, target_dir: str, importing_graph: dict):
        package_path = importing_graph["package_path"]
        graph_url = importing_graph["graph_url"]
        param_list = generate_cmd_list(context, target_dir, package_path, graph_url)
        uu_key, current_graph = await self.render_graph(
            package_path, param_list, graph_url, category=importing_graph["category"]
        )
        if uu_key is None or current_graph is None:
            return

        for preset_name in importing_graph["presets"]:
            preset = current_graph.presets.get(preset_name)
            if preset is None:
                continue
            self.preset_name = preset_name
            self.library_uid = uu_key
            preset_params = preset_inputs_to_dicts(preset.inputs)
            globalvar.library["materials"][uu_key]["presets"][preset_name] = {
                "name": preset_name,
                "values": preset_params,
                "preview": "",
            }
            param_list = generate_cmd_list(
                context,
                target_dir,
                package_path,
                graph_url,
                preset_params=preset_params,
            )
            self.report({"INFO"}, "Importing Preset {}".format(preset_name))
            await self.render_graph(package_path, param_list, graph_url, is_preset=True,
                                    preset_params=preset_params)


class SublenderOTRemoveMaterial(bpy.types.Operator):
    bl_idname = "sublender.remove_material"
    bl_label = "Remove"
    bl_description = "Remove selected material"

    @classmethod
    def poll(cls, context):
        return context.scene.sublender_library.active_material in globalvar.library["materials"]

    def execute(self, context):
        library_preference = context.scene.sublender_library
        active_material = library_preference.active_material
        if active_material not in globalvar.library["materials"]:
            return {"CANCELLED"}
        del globalvar.library["materials"][active_material]
        sync_library()
        generate_preview()
        # Category of the removed material may be empty now, fall back to All
        if len(globalvar.library_category_material_map.get(library_preference.categories, [])) == 0:
            library_preference.categories = "$ALL$"
        current_mat_list = globalvar.library_category_material_map.get(
            library_preference.categories, []
        )
        if len(current_mat_list) > 0:
            library_preference.active_material = current_mat_list[0][0]
        library_dir = os.path.realpath(get_sublender_library_dir())
        material_dir = os.path.realpath(os.path.join(library_dir, active_material))
        # Never delete anything outside the library, whatever the key contains
        if os.path.dirname(material_dir) == library_dir and os.path.isdir(material_dir):
            shutil.rmtree(material_dir, ignore_errors=True)
        return {"FINISHED"}


class SublenderOTSaveAsPreset(bpy.types.Operator):
    bl_idname = "sublender.save_as_preset"
    bl_label = "Save as Preset"
    bl_description = "Save current material as a preset"
    material_name: StringProperty()
    preset_name: StringProperty(default="Preset", name="Preset Name")
    library_uid = None

    def invoke(self, context, _):
        wm = context.window_manager
        mat = bpy.data.materials.get(self.material_name)
        if mat is None:
            return {"CANCELLED"}
        self.library_uid = mat.sublender.library_uid
        graph_source = globalvar.library["materials"].get(self.library_uid)
        if graph_source is None:
            self.report({"WARNING"}, "Material is not in the library")
            return {"CANCELLED"}

        temp_name = "Preset"
        self.preset_name = safe_name(temp_name, graph_source["presets"].keys())
        return wm.invoke_props_dialog(self)

    def draw(self, _):
        self.layout.prop(self, "preset_name")

    def execute(self, _):
        mat = bpy.data.materials.get(self.material_name)
        if mat is None:
            return {"CANCELLED"}
        self.library_uid = mat.sublender.library_uid
        library_material = globalvar.library["materials"].get(self.library_uid)
        if library_material is None:
            self.report({"WARNING"}, "Material is not in the library")
            return {"CANCELLED"}
        library_material["presets"][self.preset_name] = generate_preset(self.preset_name, self.material_name)
        bpy.ops.sublender.render_preview_async(
            library_uid=self.library_uid, preset_name=self.preset_name
        )
        return {"FINISHED"}


class SublenderOTApplyPreset(bpy.types.Operator):
    bl_idname = "sublender.apply_preset"
    bl_label = "Apply Preset"
    bl_description = "Apply preset to selected instance"

    # @classmethod
    # def poll(cls, context):
    #     return False

    def execute(self, context):
        current_material = utils.find_active_material(context)
        library_properties = context.scene.sublender_library
        active_material = library_properties.active_material
        if current_material is None:
            return {"CANCELLED"}
        active_preset_name = "$DEFAULT$"
        if len(globalvar.library_material_preset_map.get(active_material, [])) > 0:
            active_preset_name = library_properties.material_preset
        globalvar.applying_preset = True
        try:
            utils.reset_material(current_material)
            if active_preset_name != "$DEFAULT$":
                utils.apply_preset(current_material, active_preset_name)
        finally:
            globalvar.applying_preset = False
        # Manually update
        bpy.ops.sublender.render_texture_async()
        return {"FINISHED"}


class SublenderOTSaveToPreset(bpy.types.Operator):
    bl_idname = "sublender.save_to_preset"
    bl_label = "Save to Preset"
    bl_description = "Save current parameters to Preset"

    def execute(self, context):
        current_material = utils.find_active_material(context)
        library_properties = context.scene.sublender_library
        active_material = library_properties.active_material
        if current_material is None or len(globalvar.library_material_preset_map.get(active_material, [])) == 0:
            return {"CANCELLED"}
        active_preset_name = library_properties.material_preset
        bpy.ops.sublender.save_as_preset(
            material_name=current_material.name, preset_name=active_preset_name
        )
        return {"FINISHED"}


class SublenderOTReleaseLibraryTemplate(bpy.types.Operator):
    bl_idname = "sublender.release_lib_template"
    bl_label = "Release Library Template"
    bl_description = "Release Library Template"

    def execute(self, _):
        old_version = preference.get_preferences().old_version_of_template
        ensure_template_render_env(old=old_version, force=True)
        return {"FINISHED"}


def safe_name(name: str, exists):
    return formatting.unique_name(name, set(exists))


def generate_preset(preset_name: str, material_name: str):
    from . import command_line

    material_inst = bpy.data.materials.get(material_name)
    m_sublender = material_inst.sublender
    clss_name = formatting.gen_clss_name(m_sublender.graph_url)

    clss_info = globalvar.graph_clss.get(clss_name)
    graph_setting = getattr(material_inst, clss_name)
    preset_parameters = []
    for input_info in clss_info.input:
        if input_info.identifier in ("$outputsize", "$randomseed"):
            continue
        value = command_line.get_input_value(graph_setting, input_info)
        if value is None:
            continue
        if input_info.type == parser.sbsarlite.SBSARTypeEnum.IMAGE:
            if value == "":
                continue
            # Presets are used from other .blend files and the library render: no "//" paths
            value = bpy.path.abspath(value)
        preset_parameters.append(
            {
                "identifier": input_info.identifier,
                "value": command_line.convert_to_command_value(graph_setting, input_info, value),
                "type": int(input_info.type),
                "prop": input_info.prop,
            }
        )
    preset_config = {"name": preset_name, "values": preset_parameters, "preview": ""}
    return preset_config


def template_file_name(template_type: str, inverted_normal: bool) -> str:
    """Name of a preview template inside the library's template folder."""
    return os.path.basename(consts.get_template(template_type, inverted_normal, False))


def ensure_template_render_env(old=False, force=False):
    """Copy the preview templates shipped with the add-on into the library's template folder."""
    render_dir = get_sublender_library_render_dir()
    pathlib.Path(render_dir).mkdir(parents=True, exist_ok=True)
    for template_type in ("shader_ball", "cloth"):
        for inverted_normal in (False, True):
            target = os.path.join(render_dir, template_file_name(template_type, inverted_normal))
            if force or not os.path.exists(target):
                shutil.copy(consts.get_template(template_type, inverted_normal, old), target)


def ensure_library_config():
    if not os.path.exists(get_sublender_library_config_file()):
        sync_library()


def ensure_library():
    ensure_template_render_env()
    ensure_library_config()


def load_library():
    config_file = get_sublender_library_config_file()
    data = None
    if os.path.exists(config_file):  # does not exist yet the first time the library is used
        try:
            with open(config_file, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            log.error("Failed to load library config %s: %s", config_file, e)
    if not isinstance(data, dict) or not isinstance(data.get("materials"), dict):
        data = {"materials": {}, "version": "0.1.1"}
    globalvar.library = data
    generate_preview()


def get_sublender_library_config_file():
    return os.path.join(get_sublender_library_dir(), "config.json")


def get_sublender_library_dir():
    return bpy.path.abspath(preference.get_preferences().library_path)


def get_sublender_library_render_dir(append: str | None = None) -> str:
    if append is None:
        return os.path.join(get_sublender_library_dir(), "template")
    else:
        return os.path.join(get_sublender_library_dir(), "template", append)


def generate_preview():
    if globalvar.preview_collections is None:
        globalvar.preview_collections = previews.new()
    globalvar.library_category_enum.clear()
    for key in globalvar.library_category_material_map:
        globalvar.library_category_material_map[key].clear()
    category_set = set()
    for i, uu_key in enumerate(sorted(globalvar.library["materials"].keys())):
        material = globalvar.library["materials"][uu_key]
        img = material["preview"]
        label = material["label"]
        if not globalvar.preview_collections.get(img):
            thumb = globalvar.preview_collections.load(img, img, "IMAGE")
        else:
            thumb = globalvar.preview_collections[img]
        globalvar.library_category_material_map["$ALL$"].append(
            (uu_key, label, label, thumb.icon_id, i)
        )
        globalvar.library_material_preset_map[uu_key] = []
        if len(material.get("presets", {})) > 0:
            globalvar.library_material_preset_map[uu_key].append(
                ("$DEFAULT$", "Default", "Default", thumb.icon_id, 0)
            )
            p_i = 1
            for p_key in material.get("presets", {}):
                preset = material["presets"][p_key]
                preset_img = preset["preview"]
                if not globalvar.preview_collections.get(preset_img):
                    preset_thumb = globalvar.preview_collections.load(
                        preset_img, preset_img, "IMAGE"
                    )
                else:
                    preset_thumb = globalvar.preview_collections[preset_img]
                globalvar.library_material_preset_map[uu_key].append(
                    (p_key, p_key, p_key, preset_thumb.icon_id, p_i)
                )
                p_i += 1

        if material.get("category") is not None and material.get("category") != "":
            category_set.add(material.get("category"))
            if (
                    globalvar.library_category_material_map.get(
                        material.get("category")
                    )
                    is None
            ):
                globalvar.library_category_material_map[
                    material.get("category")
                ] = []
            material_tuple: globalvar.MaterialTuple = (
                uu_key,
                label,
                label,
                thumb.icon_id,
                i,
            )
            globalvar.library_category_material_map[
                material.get("category")
            ].append(material_tuple)
        else:
            globalvar.library_category_material_map["$OTHER$"].append(
                (uu_key, label, label, thumb.icon_id, i)
            )

    globalvar.library_category_enum.append(
        (
            "$ALL$",
            "All - {}".format(
                len(globalvar.library_category_material_map["$ALL$"])
            ),
            "All",
        )
    )
    for cat in sorted(category_set):
        globalvar.library_category_enum.append(
            (
                cat,
                "{} - {}".format(
                    cat, len(globalvar.library_category_material_map[cat])
                ),
                cat,
            )
        )
    globalvar.library_category_enum.append(
        (
            "$OTHER$",
            "Other - {}".format(
                len(globalvar.library_category_material_map["$OTHER$"])
            ),
            "Other",
        )
    )


def sync_library():
    config_file = get_sublender_library_config_file()
    pathlib.Path(config_file).parent.mkdir(parents=True, exist_ok=True)
    # Write to a temporary file first so a failure never leaves a truncated config behind
    temp_file = config_file + ".tmp"
    with open(temp_file, "w", encoding="utf-8") as f:
        json.dump(globalvar.library, f, indent=2)
    os.replace(temp_file, config_file)


cls_list = [
    SublenderOTRenderPreviewAsync,
    SublenderOTRemoveMaterial,
    SublenderOTSaveAsPreset,
    SublenderOTApplyPreset,
    SublenderOTSaveToPreset,
    SublenderOTReleaseLibraryTemplate,
]


def register():
    for cls in cls_list:
        bpy.utils.register_class(cls)


def unregister():
    # An empty collection is falsy (it is a dict), compare with None
    if globalvar.preview_collections is not None:
        previews.remove(globalvar.preview_collections)
    globalvar.preview_collections = None
    for cls in reversed(cls_list):
        bpy.utils.unregister_class(cls)
