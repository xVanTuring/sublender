import os
import pathlib
import logging
import typing

import bpy

from ..preference import SublenderPreferences
from ..props.material import SublenderMaterialSetting
from ..parser.sbsarlite import SbsarGraphInputData
from .. import consts, parser, render

log = logging.getLogger(__name__)


def generate_render_params(
        preferences: SublenderPreferences,
        target_material_name: str,
        m_sublender: SublenderMaterialSetting,
        input_list: list[SbsarGraphInputData],
        graph_setting,
):
    param_list = [
        "render",
        "--input",
        m_sublender.package_path,
        "--input-graph",
        m_sublender.graph_url,
    ]
    handle_input_list(graph_setting, input_list, param_list)
    handle_output(param_list, target_material_name)
    handle_render_engine(param_list, preferences)
    handle_memory(preferences.memory_budget, param_list)

    return param_list


def handle_memory(memory_budget: int, param_list: typing.List[str]):
    param_list.append("--memory-budget")
    param_list.append("{0}".format(memory_budget))


def handle_output(param_list: typing.List[str], target_material_name: str):
    param_list.append("--output-path")
    target_dir = render.texture_output_dir(target_material_name)
    pathlib.Path(target_dir).mkdir(parents=True, exist_ok=True)
    param_list.append(target_dir)
    param_list.append("--output-name")
    param_list.append("{outputNodeName}")


def handle_render_engine(
        param_list: typing.List[str],
        preferences: SublenderPreferences,
):
    engine_value, custom_value = preferences.engine_enum, preferences.custom_engine
    if engine_value != "$default$":
        if engine_value != consts.CUSTOM:
            param_list.append("--engine")
            param_list.append(engine_value)
            log.debug("using render engine  {0}".format(engine_value))
        else:
            if custom_value != "":
                param_list.append("--engine")
                param_list.append(custom_value)
                log.debug("using render engine  {0}".format(custom_value))
    else:
        log.debug("using default render engine")


def handle_input_list(
        graph_setting, input_list: list[SbsarGraphInputData], param_list: typing.List[str]
):
    for input_info in input_list:
        if input_info.identifier == "$outputsize":
            handle_input_output_size(graph_setting, input_info, param_list)
        else:
            handle_input_normal(input_info, graph_setting, param_list)


def handle_input_output_size(
        graph_setting, input_info: SbsarGraphInputData, param_list: list[str]
):
    locked = getattr(graph_setting, consts.output_size_lock, True)
    param_list.append("--set-value")
    width = getattr(graph_setting, consts.output_size_x)
    if locked:
        param_list.append("{0}@{1},{1}".format(input_info.identifier, width))
    else:
        height = getattr(graph_setting, consts.output_size_y)
        param_list.append("{0}@{1},{2}".format(input_info.identifier, width, height))


def get_input_value(graph_setting, input_info: SbsarGraphInputData):
    """Value of an input the user has changed, ``None`` while it still has its default value.

    Unchanged inputs are left out of the command line so sbsrender uses the package defaults.
    ``is_property_set`` is used because Blender 5.0 removed dict like access (``graph_setting.get``)
    to properties defined by ``bpy.props``.
    """
    prop = input_info.prop
    if not hasattr(graph_setting, prop):
        return None
    if not graph_setting.is_property_set(prop):
        return None
    return getattr(graph_setting, prop)


def handle_input_normal(
        input_info: SbsarGraphInputData, graph_setting, param_list: typing.List[str]
):
    value = get_input_value(graph_setting, input_info)
    if value is None:
        return
    if input_info.type == parser.sbsarlite.SBSARTypeEnum.IMAGE:
        if value == "":
            return
        value = bpy.path.abspath(value)
        if not os.path.exists(value):
            log.warning("Image input %s is missing: %s", input_info.identifier, value)
        param_list.append("--set-entry")
    else:
        param_list.append("--set-value")
    value = convert_to_command_value(graph_setting, input_info, value)
    param_list.append("{0}@{1}".format(input_info.identifier, value))


def _format_number(value) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, float):
        # Plain decimal notation (no exponent), without the trailing zeros
        text = ("%.6f" % value).rstrip("0").rstrip(".")
        return "0" if text in ("", "-0") else text
    return str(value)


def convert_to_command_value(graph_setting, input_info: SbsarGraphInputData, value):
    if input_info.widget == "combobox" and isinstance(value, str) and value.startswith("$NUM:"):
        return value.replace("$NUM:", "")
    if isinstance(value, str):
        return value
    if isinstance(value, (bool, int, float)):
        return _format_number(value)
    # bpy_prop_array, mathutils.Color/Vector, lists
    try:
        items = list(value)
    except TypeError:
        return str(value)
    return ",".join(_format_number(item) for item in items)
