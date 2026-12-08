"""Which program renders the textures: sbsrender or the Substance 3D Integration Tools engine.

Also turns the parameters of a material or of a library preset into the values given to the engine.
"""
import logging
import os
import sys
import typing

import bpy

from .. import consts, formatting
from ..parser.sbsarlite import SBSARTypeEnum
from . import command_line, sre_engine, sre_protocol

log = logging.getLogger(__name__)

AUTO = "AUTO"
SBSRENDER = "SBSRENDER"
SRE = "SRE"

LIBRARY_INSTANCE = "$library$"
LIBRARY_OUTPUT_SIZE = [9, 9]
ADOBE_ADDON_NAME = "Adobe Substance 3D add-on for Blender"


def toolkit_dir(preferences) -> str:
    return os.path.normpath(bpy.path.abspath(preferences.sre_path))


def sre_installed(preferences) -> bool:
    return os.path.isfile(sre_protocol.engine_binary(toolkit_dir(preferences)))


def active_backend(preferences) -> str:
    """The Integration Tools when chosen, or automatically when they are installed."""
    choice = preferences.render_backend
    if choice == AUTO:
        return SRE if sre_installed(preferences) else SBSRENDER
    return choice


def engine_config(preferences) -> sre_engine.EngineConfig:
    return sre_engine.EngineConfig(
        toolkit_dir=toolkit_dir(preferences),
        engine=preferences.sre_engine,
        cores=preferences.sre_cores,
        memory_mb=preferences.sre_memory_budget,
    )


def _plain(value):
    """A copy without references to Blender data: rendering continues after an await."""
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    return list(value)


def material_values(graph_setting, inputs) -> typing.Dict[str, typing.Any]:
    """Every input of a material: the value of the user, the default of the package otherwise.

    The engine keeps the values of the last render, so unchanged inputs are given too.
    """
    values = {}
    for input_info in inputs:
        identifier = input_info.identifier
        if identifier == "$outputsize":
            width = int(getattr(graph_setting, consts.output_size_x))
            locked = getattr(graph_setting, consts.output_size_lock, True)
            height = width if locked else int(getattr(graph_setting, consts.output_size_y))
            values[identifier] = [width, height]
            continue
        value = command_line.get_input_value(graph_setting, input_info)
        if input_info.type == SBSARTypeEnum.IMAGE:
            path = bpy.path.abspath(value) if value else ""
            if path and not os.path.isfile(path):
                # Like with sbsrender: rendered without the image instead of failing
                log.warning("Image input %s is missing: %s", identifier, path)
                path = ""
            values[identifier] = path
            continue
        if value is None:
            value = input_info.default
        if value is not None:
            values[identifier] = _plain(value)
    return values


def preset_values(graph, preset_params) -> typing.Dict[str, typing.Any]:
    """Values of a library preview: the package defaults changed by the preset, 512 x 512."""
    values = {}
    for input_info in graph.inputs:
        if input_info.type == SBSARTypeEnum.IMAGE:
            values[input_info.identifier] = ""
        elif input_info.default is not None:
            values[input_info.identifier] = input_info.default
    values["$outputsize"] = LIBRARY_OUTPUT_SIZE
    for param in preset_params or []:
        values[param["identifier"]] = param["value"]
    return values


def material_output_requests(graph_setting, output_names) -> typing.List[sre_engine.OutputRequest]:
    return [
        sre_engine.OutputRequest(
            identifier=name,
            file_stem=name,
            format=getattr(graph_setting, formatting.sb_output_format_to_prop(name), "png"),
            bit_depth=getattr(graph_setting, formatting.sb_output_dep_to_prop(name), "0"),
        )
        for name in output_names
    ]


def adobe_addon_enabled() -> bool:
    """Adobe's Substance 3D add-on shares the engine and the process id of this Blender."""
    for name in bpy.context.preferences.addons.keys():
        module = sys.modules.get(name)
        if getattr(module, "bl_info", {}).get("name") == ADOBE_ADDON_NAME:
            return True
    return False


def prune_engine_instances():
    """Packages loaded in the engine for materials which were deleted or renamed are removed."""
    keep = {material.name for material in bpy.data.materials}
    keep.add(LIBRARY_INSTANCE)
    sre_engine.get_session().prune(keep)
