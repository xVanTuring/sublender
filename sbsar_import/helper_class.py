import bpy
import mathutils

from .. import globalvar, consts


class VectorWrapper(object):
    def __init__(self, vec):
        self.vec = vec

    @property
    def x(self):
        return self.vec[0]

    @property
    def y(self):
        return self.vec[1]

    @property
    def z(self):
        return self.vec[2]

    @property
    def w(self):
        return self.vec[3]


class EvalDelegate(object):
    """Gives ``visibleIf`` expressions access to the current parameter values: ``input["identifier"]``."""

    material_name = ""
    clss_name = ""

    def __init__(self, material_name, clss_name):
        self.material_name = material_name
        self.clss_name = clss_name

    @property
    def graph_setting(self):
        material = bpy.data.materials.get(self.material_name)
        if material is None:
            return None
        return getattr(material, self.clss_name, None)

    @graph_setting.setter
    def graph_setting(self, _):
        # Kept for backward compatibility, the value is always looked up from the material.
        pass

    def _find_prop(self, identifier: str):
        clss_info = globalvar.graph_clss.get(self.clss_name)
        if clss_info is None:
            return None
        for input_info in clss_info.sbs_graph.inputs:
            if input_info.identifier == identifier:
                return input_info.prop
        return None

    def __getitem__(self, identifier: str):
        graph_setting = self.graph_setting
        if graph_setting is None:
            return False
        if identifier == "$outputsize":
            width = int(getattr(graph_setting, consts.output_size_x))
            if getattr(graph_setting, consts.output_size_lock):
                height = width
            else:
                height = int(getattr(graph_setting, consts.output_size_y))
            return VectorWrapper([width, height])

        prop_name = self._find_prop(identifier)
        if prop_name is None:
            return False
        value = getattr(graph_setting, prop_name, None)
        if isinstance(value, (mathutils.Color, mathutils.Vector)) or isinstance(
                value, bpy.types.bpy_prop_array
        ):
            return VectorWrapper(value)
        if isinstance(value, str) and value.startswith("$NUM:"):
            value = int(value.replace("$NUM:", ""))
        return value
