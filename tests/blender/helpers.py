import bpy
import xmltodict

from sublender import formatting, property_group, globalvar
from sublender.parser import sbsarlite
from tests.fixtures import samples


def wood_graph():
    return sbsarlite.parse_sbsar_raw(xmltodict.parse(samples.SINGLE_GRAPH_XML)).graphs[0]


def prop(uid):
    return "sbp_" + uid


def register_wood():
    graph = wood_graph()
    clss_name, clss_info = property_group.ensure_graph_property_group(graph, graph.pkgUrl)
    return graph, clss_name, clss_info


def new_material(name, graph, package_path="/tmp/wood_planks.sbsar"):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    material.sublender.graph_url = graph.pkgUrl
    material.sublender.package_path = package_path
    return material


def cleanup():
    property_group.unregister_all()
    globalvar.clear()
    for material in list(bpy.data.materials):
        bpy.data.materials.remove(material)


def clss_name_of(graph):
    return formatting.gen_clss_name(graph.pkgUrl)
