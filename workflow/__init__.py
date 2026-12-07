import json
import logging
import os

import bpy

from .. import globalvar, consts


log = logging.getLogger(__name__)


def is_type(val, type_str: str):
    node_type = getattr(bpy.types, type_str, None)
    return node_type is not None and isinstance(val, node_type)


def ensure_nodes(mat: bpy.types.Material, template, clear_nodes: bool):
    node_list = mat.node_tree.nodes
    if clear_nodes:
        node_list.clear()
    for node_info in template["nodes"]:
        node_inst = node_list.get(node_info["name"])
        if (node_inst is not None) and (is_type(node_inst, node_info["type"])):
            # reset position here
            if node_info.get("location", None) is not None:
                node_inst.location = node_info["location"]
            continue
        node_inst = node_list.new(type=node_info["type"])
        node_inst.name = node_info["name"]
        if node_info.get("label", None) is not None:
            node_inst.label = node_info["label"]
        if node_info.get("location", None) is not None:
            node_inst.location = node_info["location"]
        if node_info.get("hide", False):
            node_inst.hide = True
        if node_info.get("prop") is not None:
            for prop_item in node_info.get("prop"):
                temp = node_inst
                path_list = prop_item["path"].split(".")
                for prop_name in path_list[:-1]:
                    temp = getattr(temp, prop_name)
                    if temp is None:
                        break
                setattr(temp, path_list[-1], prop_item["value"])
        if node_info.get("inputs") is not None:
            for input_item in node_info.get("inputs"):
                socket = node_inst.inputs.get(input_item["name"])
                if socket is None:
                    log.warning("Node %s has no input %s", node_info["name"], input_item["name"])
                    continue
                socket.default_value = input_item["value"]


def ensure_link(mat, template):
    node_list = mat.node_tree.nodes
    node_links = mat.node_tree.links
    for link in template["links"]:
        from_info, to_info = link.split("/")
        from_name, from_socket = from_info.split(".")
        to_name, to_socket = to_info.split(".")
        from_node = node_list.get(from_name)
        to_node = node_list.get(to_name)
        if from_node is None or to_node is None:
            log.warning("Skip link %s, node is missing", link)
            continue
        output_socket = from_node.outputs.get(from_socket)
        input_socket = to_node.inputs.get(to_socket)
        if output_socket is None or input_socket is None:
            log.warning("Skip link %s, socket is missing", link)
            continue
        node_links.new(output_socket, input_socket)


def ensure_options(mat, template):
    if template.get("options") is not None:
        for option in template.get("options"):
            if option == "displacement":
                set_displacement_method(mat, "DISPLACEMENT")


def set_displacement_method(mat, method: str):
    # Blender 4.1 moved displacement_method from the Cycles settings to the material
    if hasattr(mat, "displacement_method"):
        mat.displacement_method = method
    elif getattr(mat, "cycles", None) is not None and hasattr(mat.cycles, "displacement_method"):
        mat.cycles.displacement_method = method


def load_default_texture(mat, template):
    default_color = os.path.join(consts.RESOURCES_PATH, "default_color.png")
    default_normal = os.path.join(consts.RESOURCES_PATH, "default_normal.png")
    default_color_node = bpy.data.images.load(default_color, check_existing=True)
    default_normal_node = bpy.data.images.load(default_normal, check_existing=True)
    for texture in template["texture"]:
        texture_node: bpy.types.ShaderNodeTexImage = mat.node_tree.nodes.get(texture)
        if texture_node is not None:
            if texture == "normal":
                texture_node.image = default_normal_node
            else:
                texture_node.image = default_color_node


def inflate_template(mat, template_name: str, clear_nodes=False):
    template = globalvar.material_templates.get(template_name)
    if template is None:
        return
    if mat.node_tree is None:
        # Before 5.0 a material only has a node tree with use_nodes enabled
        mat.use_nodes = True
    ensure_nodes(mat, template, clear_nodes)
    ensure_link(mat, template)
    ensure_options(mat, template)
    load_default_texture(mat, template)


def load_material_workflows():
    template_path = consts.WORKFLOW_PATH
    files = os.listdir(template_path)
    files.sort()

    globalvar.material_template_enum.clear()
    globalvar.material_templates.clear()

    for file_name_full in files:
        full_file_path = os.path.join(template_path, file_name_full)
        if os.path.isfile(full_file_path):
            file_name, file_ext = os.path.splitext(file_name_full)
            if file_ext == ".json":
                with open(full_file_path, "r", encoding="utf-8") as f:
                    material_temp = json.load(f)
                    globalvar.material_templates[file_name_full] = material_temp
                    globalvar.material_template_enum.append(
                        (
                            file_name_full,
                            material_temp.get("name", file_name),
                            material_temp.get("description", file_name_full),
                        )
                    )
    globalvar.material_template_enum.append(
        (
            consts.CUSTOM,
            "Custom",
            "Custom Workflow, empty material will be generated.",
        )
    )
