import logging
import typing

import bpy
from bpy.props import BoolProperty, EnumProperty

from .. import async_loop, parser, globalvar, consts, ui, preference, props, formatting
from ..datatypes import GraphClassInfoData, GraphClassGroupInfoData, GraphClassOutputInfoData, OutputInfoData

log = logging.getLogger(__name__)


def ensure_graph_property_group(
        sbs_graph: parser.sbsarlite.SbsarGraphData, graph_url: str
) -> typing.Tuple[str, GraphClassInfoData]:
    clss_name = formatting.gen_clss_name(graph_url)
    existing = globalvar.graph_clss.get(clss_name)
    if existing is not None:
        # The class is identified by the graph url only (stored in .blend files, can't change):
        # graphs of different packages with the same url share the class of the first one.
        if [i.identifier for i in existing.input] != [i.identifier for i in sbs_graph.inputs] or [
            o.name for o in existing.output_info.list
        ] != [o.identifier for o in sbs_graph.outputs]:
            log.warning(
                "Another package with a different graph %s is already loaded, its parameters are used",
                graph_url,
            )
        return clss_name, existing

    all_inputs = sbs_graph.inputs
    all_outputs = sbs_graph.outputs
    _anno_obj = {}
    prop_input_map = {}

    for input_info in all_inputs:
        if input_info.identifier == "$outputsize":
            addon_prefs = preference.get_preferences()
            _anno_obj[consts.output_size_x] = EnumProperty(
                items=consts.output_size_one_enum,
                default=addon_prefs.output_size_x,
                update=output_size_updated,
            )
            _anno_obj[consts.output_size_y] = EnumProperty(
                items=consts.output_size_one_enum,
                default=(
                    addon_prefs.output_size_x
                    if addon_prefs.output_size_lock
                    else addon_prefs.output_size_y
                ),
                update=output_size_updated,
            )
            _anno_obj[consts.output_size_lock] = BoolProperty(
                default=addon_prefs.output_size_lock, update=output_size_updated
            )
            _anno_obj[consts.update_when_sizing] = BoolProperty(
                name="Update texture when change size", default=True
            )
            prop_input_map[input_info.prop] = input_info
            continue

        annotation = build_input_property(input_info)
        if annotation is None:
            # Unsupported input type (e.g. font), it can't be edited in Blender
            continue
        prop_input_map[input_info.prop] = input_info
        _anno_obj[input_info.prop] = annotation

    def parse_output(_output: parser.sbsarlite.SbsarGraphOutputData):
        _anno_obj[formatting.sb_output_to_prop(_output.identifier)] = BoolProperty(
            name=_output.label,
            default=False,
            update=sbsar_output_updated_name(_output.identifier),
        )
        _anno_obj[formatting.sb_output_format_to_prop(_output.identifier)] = EnumProperty(
            name="Format", items=consts.format_list, default="png"
        )
        _anno_obj[formatting.sb_output_dep_to_prop(_output.identifier)] = EnumProperty(
            name="Bit Depth", items=consts.output_bit_depth, default="0"
        )

    output_info = graph_output_parse(all_outputs, parse_output)

    group_tree, group_map = parser.parse_sbsar_group(sbs_graph)
    generate_sub_panel(group_map, graph_url)
    _anno_obj[consts.SBS_CONFIGURED] = BoolProperty(
        name="SBS Configured",
        default=False,
    )
    clss = type(clss_name, (bpy.types.PropertyGroup,), {"__annotations__": _anno_obj})
    bpy.utils.register_class(clss)

    globalvar.graph_clss[clss_name] = GraphClassInfoData(
        clss=clss,
        input=all_inputs,
        prop_input_map=prop_input_map,
        group_info=GraphClassGroupInfoData(tree=group_tree, map=group_map),
        output_info=output_info,
        sbs_graph=sbs_graph,
    )
    setattr(bpy.types.Material, clss_name, bpy.props.PointerProperty(type=clss))

    return clss_name, globalvar.graph_clss.get(clss_name)


def build_property_kwargs(input_info: parser.sbsarlite.SbsarGraphInputData):
    """Returns ``(property_function, keyword_arguments)`` for a sbsar input,
    or ``(None, None)`` when the input type can't be represented in Blender."""
    type_enum = parser.sbsarlite.SBSARTypeEnum
    if input_info.type < 0 or input_info.type >= len(consts.sbsar_type_to_property):
        return None, None
    (prop_type, prop_size) = consts.sbsar_type_to_property[input_info.type]
    if prop_type is None:
        return None, None
    kwargs = {}
    if prop_size is not None:
        kwargs["size"] = prop_size

    is_toggle = input_info.type == type_enum.INTEGER1 and input_info.widget == "togglebutton"
    is_combo = (
            input_info.type == type_enum.INTEGER1
            and input_info.widget == "combobox"
            and input_info.combo_items
    )
    if is_toggle:
        prop_type = BoolProperty
        if input_info.default is not None:
            kwargs["default"] = bool(input_info.default)
    elif is_combo:
        prop_type = EnumProperty
        kwargs["items"] = input_info.combo_items
        identifiers = [item[0] for item in input_info.combo_items]
        if input_info.default in identifiers:
            kwargs["default"] = input_info.default
    else:
        default = input_info.default
        if default is not None:
            if prop_size is not None:
                if not isinstance(default, list):
                    default = [default] * prop_size
                default = (list(default) + [default[-1]] * prop_size)[:prop_size]
            elif isinstance(default, list):
                default = default[0]
            kwargs["default"] = default
        if input_info.type != type_enum.IMAGE and input_info.type != type_enum.STRING:
            # A clamped slider can't go out of range, otherwise min/max are only slider hints.
            min_key, max_key = ("min", "max") if input_info.clamp else ("soft_min", "soft_max")
            if input_info.min is not None:
                kwargs[min_key] = input_info.min
            if input_info.max is not None:
                kwargs[max_key] = input_info.max
            if input_info.step is not None:
                kwargs["step"] = int(input_info.step) if input_info.type >= type_enum.INTEGER1 else input_info.step
    if input_info.type == type_enum.IMAGE:
        kwargs["subtype"] = "FILE_PATH"
    if input_info.type in (type_enum.FLOAT3, type_enum.FLOAT4) and input_info.widget == "color":
        kwargs["min"] = 0.0
        kwargs["max"] = 1.0
        kwargs.pop("soft_min", None)
        kwargs.pop("soft_max", None)
        kwargs["subtype"] = "COLOR"
    if input_info.label:
        kwargs["name"] = input_info.label
    return prop_type, kwargs


def build_input_property(input_info: parser.sbsarlite.SbsarGraphInputData):
    prop_type, kwargs = build_property_kwargs(input_info)
    if prop_type is None:
        return None
    kwargs["update"] = sbsar_input_updated_uid(input_info.uid)
    return prop_type(**kwargs)


def unregister_all():
    """Unregister every dynamically generated panel and property group class."""
    for clss in reversed(globalvar.sub_panel_clss_list):
        try:
            bpy.utils.unregister_class(clss)
        except RuntimeError:
            pass
    globalvar.sub_panel_clss_list.clear()
    for clss_name, class_info in list(globalvar.graph_clss.items()):
        if hasattr(bpy.types.Material, clss_name):
            try:
                delattr(bpy.types.Material, clss_name)
            except (AttributeError, RuntimeError):
                pass
        try:
            bpy.utils.unregister_class(class_info.clss)
        except RuntimeError:
            pass
    globalvar.graph_clss.clear()
    globalvar.eval_delegate_map.clear()


def request_render(graph_setting, context, **operator_kwargs):
    """Render the material owning ``graph_setting``, which is not always the active one."""
    async_loop.call_operator_later(
        context, "sublender.render_texture_async", target_material=graph_setting.id_data.name, **operator_kwargs
    )


def live_update_enabled(context) -> bool:
    return props.get_scene_setting(context).live_update and not globalvar.applying_preset


def sbsar_input_updated_uid(input_id: str):
    def fn(self, context):
        if live_update_enabled(context):
            request_render(self, context, input_id=input_id)

    return fn


def sbsar_output_updated_name(sbs_id: str):
    def sbsar_output_updated(self, context):
        prop_name = formatting.sb_output_to_prop(sbs_id)
        if getattr(self, consts.SBS_CONFIGURED) and getattr(self, prop_name):
            request_render(self, context, texture_name=sbs_id)

    return sbsar_output_updated


def output_size_updated(self, context):
    if getattr(self, consts.output_size_lock) and getattr(
            self, consts.output_size_y
    ) != getattr(self, consts.output_size_x):
        # Triggers this callback again, the second call does the rendering
        setattr(self, consts.output_size_y, getattr(self, consts.output_size_x))
        return
    if getattr(self, consts.update_when_sizing) and live_update_enabled(context):
        request_render(self, context)


def generate_sub_panel(
        group_map: typing.Dict[str, parser.GroupInfoData], graph_url: str
):
    for group_key in group_map.keys():
        cur_group = group_map.get(group_key)
        group_name_map = {"$UNGROUPED$": "Parameters"}
        displace_name = group_name_map.get(cur_group.nameInShort, cur_group.nameInShort)
        parent_name = "/".join(group_key.split("/")[:-1])
        bl_parent_id = ""
        if parent_name != "":
            bl_parent_id = formatting.sub_panel_name(parent_name, graph_url)
        p_clss = type(
            formatting.sub_panel_name(group_key, graph_url),
            (ui.SublenderPTPropBase,),
            {
                "bl_label": displace_name,
                "bl_parent_id": bl_parent_id,
                "graph_url": graph_url,
                "group_info": cur_group,
            },
        )
        bpy.utils.register_class(p_clss)
        globalvar.sub_panel_clss_list.append(p_clss)


def graph_output_parse(
        outputs: list[parser.sbsarlite.SbsarGraphOutputData], exec_per=None
) -> GraphClassOutputInfoData:
    output_list_dict: dict[str, OutputInfoData] = {}
    output_list: typing.List[OutputInfoData] = []
    output_usage_dict: typing.Dict[str, typing.List[str]] = {}
    for output in outputs:
        if exec_per is not None:
            exec_per(output)
        usages = output.usages
        output_graph = OutputInfoData(
            name=output.identifier,
            usages=usages,
            label=output.label,
            uid=output.uid,
        )
        output_list_dict[output.identifier] = output_graph
        output_list.append(output_graph)
        for usage in usages:
            if output_usage_dict.get(usage) is None:
                output_usage_dict[usage] = []
            output_usage_dict[usage].append(output.identifier)
    return GraphClassOutputInfoData(
        list=output_list, dict=output_list_dict, usage=output_usage_dict
    )
