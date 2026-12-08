import os

import bpy
from bpy.props import StringProperty, BoolProperty, EnumProperty

from .. import async_loop, globalvar


def package_path_updated(self, context):
    # The file browser stores paths relative to the .blend file ("//"), which neither os.path
    # nor sbsrender understand: keep the absolute path. Assigning it calls this callback again.
    absolute = os.path.normpath(bpy.path.abspath(self.package_path)) if self.package_path else ""
    if absolute != self.package_path:
        self.package_path = absolute
        return
    if self.package_missing:
        async_loop.call_operator_later(context, "sublender.load_missing_sbsar", sbsar_path=self.package_path)


class SublenderMaterialSetting(bpy.types.PropertyGroup):
    package_path: StringProperty(
        name="Package Path", subtype="FILE_PATH", update=package_path_updated
    )
    graph_url: StringProperty(name="Graph URL")
    show_setting: BoolProperty(name="Show Params", default=True)
    material_template: EnumProperty(
        name="Material Template", items=globalvar.material_template_enum
    )
    uuid: StringProperty(name="UUID of this material", default="")
    package_missing: BoolProperty()
    package_loaded: BoolProperty(default=False)
    library_uid: StringProperty(default="")


def get_material_sublender(material) -> SublenderMaterialSetting:
    return material.sublender


cls_list = [SublenderMaterialSetting]


def register():
    for cls in cls_list:
        bpy.utils.register_class(cls)
    bpy.types.Material.sublender = bpy.props.PointerProperty(
        type=SublenderMaterialSetting
    )


def unregister():
    del bpy.types.Material.sublender
    for cls in reversed(cls_list):
        bpy.utils.unregister_class(cls)
