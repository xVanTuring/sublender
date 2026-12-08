import os
import platform

import bpy
from bpy.props import (
    StringProperty,
    BoolProperty,
    EnumProperty,
    IntProperty,
    FloatProperty,
)

from . import consts

default_library_path = os.path.expanduser("~/Documents/Sublender")

if platform.system() == "Linux":
    sbsrender_candidates = (
        "/opt/Adobe/Adobe_Substance_3D_Designer/sbsrender",
        "/opt/Allegorithmic/Substance_Designer/sbsrender",
    )
elif platform.system() == "Windows":
    sbsrender_candidates = (
        "C:\\Program Files\\Adobe\\Adobe Substance 3D Designer\\sbsrender.exe",
        "C:\\Program Files\\Allegorithmic\\Substance Designer\\sbsrender.exe",
    )
else:
    sbsrender_candidates = (
        "/Applications/Adobe Substance 3D Designer.app/Contents/MacOS/sbsrender",
        "/Applications/Substance Designer.app/Contents/MacOS/sbsrender",
    )
# The first installed one, the newest install location otherwise
default_sbsrender_path = next(
    (path for path in sbsrender_candidates if os.path.exists(path)), sbsrender_candidates[0]
)


def output_size_x_updated(self, _):
    if self.output_size_lock and self.output_size_y != self.output_size_x:
        self.output_size_y = self.output_size_x


thank_list = ["kalish", "miurahr", "martinblech"]


# noinspection PyTypeChecker
class SublenderPreferences(bpy.types.AddonPreferences):
    # this must match the add-on name, use '__package__'
    # when defining this in a submodule of a python package.
    bl_idname = __package__

    output_size_x: EnumProperty(
        name="Width", items=consts.output_size_one_enum, default="8", update=output_size_x_updated
    )
    output_size_y: EnumProperty(
        name="Height", items=consts.output_size_one_enum, default="8"
    )
    output_size_lock: BoolProperty(default=True, update=output_size_x_updated)

    enable_visible_if: BoolProperty(name="Enable Visible If")
    enable_output_params: BoolProperty(name="Enable Output Params")

    engine_enum: EnumProperty(
        items=[
            (
                "$default$",
                "Unspecified",
                "Unspecified, it will use the default engine.",
            ),
            (
                "d3d11pc",
                "d3d11pc(GPU,windows)",
                "d3d11pc: it will use dx11 as render engine, might not be available in linux",
            ),
            ("sse2", "sse2(CPU)", "sse2"),
            ("ogl3", "ogl3(GPU,non-windows)", "ogl3"),
            (
                "d3d10pc",
                "d3d10pc(GPU,2019)",
                "similar to d3d11pc, but for substance 2019",
            ),
            ("neon", "neon(GPU,macOS)", "available in macOS"),
            (consts.CUSTOM, "Custom", "Custom"),
        ],
        default="$default$",
        name="Substance Render Engine",
    )
    custom_engine: StringProperty(name="Custom Engine", default="")
    render_backend: EnumProperty(
        name="Renderer",
        items=[
            ("AUTO", "Automatic", "Substance 3D Integration Tools when installed, sbsrender otherwise"),
            ("SBSRENDER", "sbsrender", "sbsrender of Substance 3D Designer or the Automation Toolkit"),
            ("SRE", "Substance 3D Integration Tools", "The free engine of Adobe's Substance 3D add-on for Blender"),
        ],
        default="AUTO",
    )
    sre_path: StringProperty(
        name="Integration Tools Path",
        description="Folder of the Substance 3D Integration Tools (substance_remote_engine)",
        default=consts.sre_default_dir,
        subtype="DIR_PATH",
    )
    sre_engine: EnumProperty(
        name="Engine",
        description="Render engine of the Integration Tools, applied when it starts",
        items=consts.sre_engine_items,
        default=consts.sre_engine_items[0][0],
    )
    sre_cores: IntProperty(name="CPU Cores", min=1, max=256, default=32)
    sre_memory_budget: IntProperty(name="Memory Budget (MB)", min=256, default=2048)
    sbs_render: StringProperty(
        name="Sbsrender Path", default=default_sbsrender_path, subtype="FILE_PATH"
    )
    memory_budget: IntProperty(name="Memory Budget (MB)", min=0, default=1000)
    hide_channels: BoolProperty(name="Hide Channels Group", default=False)
    library_preview_engine: EnumProperty(
        name="Default Library Render Engine",
        items=[("eevee", "Eevee", ""), ("cycles", "Cycles", "")],
        default="eevee",
    )
    library_path: StringProperty(
        name="Library Path(restart required)",
        default=default_library_path,
        subtype="DIR_PATH",
    )

    old_version_of_template: BoolProperty(name="Old Version of Template")

    rerender_affected_texture: BoolProperty(
        name="Render texture affected by inputs", default=True
    )

    render_delay: FloatProperty(
        default=0.2, name="Seconds to wait for new render request"
    )

    def draw(self, _):
        from .render import backend

        layout = self.layout
        layout.prop(self, "render_backend")
        box = layout.box()
        active = backend.active_backend(self)
        if active == backend.SRE:
            installed = backend.sre_installed(self)
            box.label(
                text="Rendering with the Substance 3D Integration Tools" if installed
                else "Substance 3D Integration Tools not found in this folder",
                icon="CHECKMARK" if installed else "ERROR",
            )
            box.prop(self, "sre_path")
            row = box.row()
            row.prop(self, "sre_engine")
            row.prop(self, "sre_cores")
            row.prop(self, "sre_memory_budget")
        else:
            box.label(text="Rendering with sbsrender")
            box.prop(self, "sbs_render")
            row = box.row()
            row.prop(self, "engine_enum")
            row.prop(self, "memory_budget")
            if self.engine_enum == consts.CUSTOM:
                box.prop(self, "custom_engine")
            if self.render_backend == backend.AUTO:
                box.label(text="The Substance 3D Integration Tools are used once installed in:")
                box.prop(self, "sre_path")
        layout.prop(self, "library_path")
        row = layout.row()
        row.prop(self, "output_size_x", text="Default Texture Size")
        row.prop(self, "output_size_lock", toggle=1, icon_only=True, icon="LINKED")
        if self.output_size_lock:
            row.prop(self, "output_size_x", text="")
        else:
            row.prop(self, "output_size_y", text="")
        row = layout.row()
        row.prop(self, "enable_output_params", toggle=1)
        row.prop(self, "enable_visible_if", toggle=1, icon="HIDE_OFF")
        layout.prop(self, "hide_channels", toggle=1)
        layout.prop(self, "library_preview_engine")

        layout.prop(self, "rerender_affected_texture")

        layout.separator()
        layout.label(text="Library:")
        column = layout.row()
        column.prop(self, "old_version_of_template")
        column.operator("sublender.release_lib_template")

        layout.separator()
        layout.label(text="Special Thanks to YOU and: ")
        layout.label(text=", ".join(thank_list))
        layout.separator()
        layout.label(text="This is a free software at: https://github.com/xVanTuring/sublender")


ADDON_PACKAGE = __package__


def get_preferences() -> SublenderPreferences:
    # The package name is "sublender" for a legacy add-on and "bl_ext.<repo>.sublender" for an extension
    return bpy.context.preferences.addons[ADDON_PACKAGE].preferences


def register():
    bpy.utils.register_class(SublenderPreferences)


def unregister():
    bpy.utils.unregister_class(SublenderPreferences)
