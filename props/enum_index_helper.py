"""Index storage for dynamic EnumProperty items with ``get``/``set`` callbacks.

The selected value is stored in a separate hidden ``IntProperty`` called ``<name>_index``
instead of ``self[name]``: Blender 5.0 no longer allows dict like access (``self["name"]``)
to properties defined by ``bpy.props``.
"""
import bpy
from bpy.props import IntProperty


def index_prop_name(name: str) -> str:
    return "{}_index".format(name)


def index_property(name: str):
    return IntProperty(name="{} Index".format(name), default=0, options={"HIDDEN"})


def get_idx(enum_items, name: str):
    storage = index_prop_name(name)

    def get_x(self):
        items = enum_items(self, bpy.context) if callable(enum_items) else enum_items
        if not items:
            return 0
        value = getattr(self, storage, 0)
        values = [item[4] if len(item) > 4 else i for i, item in enumerate(items)]
        if value in values:
            return value
        return values[0]

    return get_x


def set_idx(name):
    storage = index_prop_name(name)

    def setter(self, value):
        setattr(self, storage, value)

    return setter
