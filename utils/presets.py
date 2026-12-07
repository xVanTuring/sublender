import logging

from .. import parser, globalvar, formatting

logger = logging.getLogger(__name__)


def _array_length(graph_setting, prop: str) -> int:
    rna_prop = graph_setting.bl_rna.properties.get(prop)
    if rna_prop is None:
        return 0
    return getattr(rna_prop, "array_length", 0)


def apply_preset(material, preset_name: str):
    """Set the parameters of ``material`` to the values of a library preset.

    Live update is suspended meanwhile, the caller renders once afterwards.
    """
    previous = globalvar.applying_preset
    globalvar.applying_preset = True
    try:
        _apply_preset(material, preset_name)
    finally:
        globalvar.applying_preset = previous


def _apply_preset(material, preset_name: str):
    material_id = material.sublender.library_uid
    clss_name = formatting.gen_clss_name(material.sublender.graph_url)
    clss_info = globalvar.graph_clss.get(clss_name)
    if clss_info is None or not hasattr(material, clss_name):
        logger.warning("Graph %s of material %s is not loaded", material.sublender.graph_url, material.name)
        return
    graph_setting = getattr(material, clss_name)
    prop_input_map = clss_info.prop_input_map
    material_info = globalvar.library["materials"].get(material_id)
    if material_info is None:
        logger.warning("Material %s is not in the library", material_id)
        return
    preset = material_info["presets"].get(preset_name)
    if preset is None:
        logger.warning("Preset %s is not found", preset_name)
        return
    for p_value in preset["values"]:
        if p_value["identifier"] in ("$outputsize", "$randomseed"):
            continue
        prop = p_value["prop"]
        input_info = prop_input_map.get(prop)
        if input_info is None or not hasattr(graph_setting, prop):
            # The package changed since the preset was saved
            logger.warning("Preset input %s doesn't exist anymore", p_value["identifier"])
            continue
        parsed_value = p_value["value"]
        if isinstance(parsed_value, str):
            parsed_value = parser.sbsarlite.parse_str_value(parsed_value, p_value["type"])
        if parsed_value is None:
            continue
        if p_value["type"] == parser.sbsarlite.SBSARTypeEnum.INTEGER1:
            if input_info.widget == "combobox" and input_info.combo_items is not None:
                parsed_value = "$NUM:{0}".format(parsed_value)
            elif input_info.widget == "togglebutton":
                parsed_value = bool(parsed_value)

        array_length = _array_length(graph_setting, prop)
        if array_length:
            if not isinstance(parsed_value, list):
                parsed_value = [parsed_value]
            # Presets saved from an older definition may have a different size
            if len(parsed_value) > array_length:
                parsed_value = parsed_value[:array_length]
            elif len(parsed_value) < array_length:
                current = list(getattr(graph_setting, prop))
                parsed_value = list(parsed_value) + current[len(parsed_value):]
        elif isinstance(parsed_value, list):
            parsed_value = parsed_value[0]
        try:
            setattr(graph_setting, prop, parsed_value)
        except (ValueError, TypeError) as err:
            logger.error(
                "Failed to apply preset input %s (property %s) with value %r: %s",
                p_value["identifier"],
                prop,
                parsed_value,
                err,
            )
