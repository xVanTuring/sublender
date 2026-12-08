import os
import platform

from bpy.props import (
    FloatProperty,
    FloatVectorProperty,
    IntProperty,
    StringProperty,
    IntVectorProperty,
)

UNGROUPED = "$UNGROUPED$"
SBS_CONFIGURED = "$CONFIGURED"
CUSTOM = "$CUSTOM$"
output_size_one_enum = [
    ("0", "1", "1"),
    ("1", "2", "2"),
    ("2", "4", "4"),
    ("3", "8", "8"),
    ("4", "16", "16"),
    ("5", "32", "32"),
    ("6", "64", "64"),
    ("7", "128", "128"),
    ("8", "256", "256"),
    ("9", "512", "512"),
    ("10", "1024", "1024"),
    ("11", "2048", "2048"),
    ("12", "4096", "4096"),
    ("13", "8192", "8192"),
]

ADDON_DIR = os.path.join(os.path.dirname(__file__), "../")

WORKFLOW_PATH = os.path.join(ADDON_DIR, "workflow")
RESOURCES_PATH = os.path.join(ADDON_DIR, "resources")

output_size_x = "$sb_output_size_x"
output_size_y = "$sb_output_size_y"
output_size_lock = "$sb_output_size_lock"
update_when_sizing = "$update_when_sizing"
usage_color_dict = ["baseColor", "ambientOcclusion"]

old_sublender_template_path = "old"


def get_template(type, inverted_normal, old):
    file_folder = os.path.join(
        ADDON_DIR, "resources", old_sublender_template_path if old else ""
    )
    file_name = ""
    if type == "shader_ball":
        if inverted_normal:
            file_name = "preview_template_invert"
        else:
            file_name = "preview_template"
    elif type == "cloth":
        if inverted_normal:
            file_name = "preview_cloth_template_invert"
        else:
            file_name = "preview_cloth_template"
    file_name += ".blend"
    return os.path.join(file_folder, file_name)


sbsar_type_to_property = [
    (
        FloatProperty,
        None,
    ),
    (
        FloatVectorProperty,
        2,
    ),
    (
        FloatVectorProperty,
        3,
    ),
    (
        FloatVectorProperty,
        4,
    ),
    (IntProperty, None),
    (StringProperty, None),
    (StringProperty, None),
    (None, None),
    (IntVectorProperty, 2),
    (IntVectorProperty, 3),
    (IntVectorProperty, 4),
]
format_list = [
    ("png", "PNG", "PNG"),
    ("jpg", "JPG", "JPG"),
    ("tiff", "TIFF", "TIFF"),
    ("hdr", "HDR", "HDR"),
    ("exr", "EXR", "EXR"),
]
output_bit_depth = [
    ("0", "Default", "Default"),
    ("8", "Int 8", "Int 8"),
    ("16", "Int 16", "Int 16"),
    ("16f", "Float 16", "Float 16"),
    ("32f", "Float 32", "Float 32"),
]

# Substance 3D Integration Tools (Substance Remote Engine): install folder of Adobe's installer.
# The GPU engine comes first, it is the default: the textures are the same as sbsrender's (CPU differs a little)
if platform.system() == "Windows":
    sre_binary_name = "substance_remote_engine.exe"
    sre_default_dir = os.path.join(os.path.expanduser("~"), "AppData", "Roaming", "Adobe", "Substance3DIntegrationTools")
    sre_engine_items = [("DX", "DirectX", ""), ("CPU", "CPU", ""), ("VK", "Vulkan", ""), ("OGL", "OpenGL", "")]
elif platform.system() == "Darwin":
    sre_binary_name = "substance_remote_engine"
    sre_default_dir = os.path.join(
        os.path.expanduser("~"), "Library", "Application Support", "Adobe", "Substance3DIntegrationTools"
    )
    sre_engine_items = [("MTL", "Metal", ""), ("CPU", "CPU", ""), ("VK", "Vulkan", ""), ("OGL", "OpenGL", "")]
else:
    sre_binary_name = "substance_remote_engine"
    sre_default_dir = os.path.join(os.path.expanduser("~"), "Adobe", "Substance3DIntegrationTools")
    sre_engine_items = [("OGL", "OpenGL", ""), ("CPU", "CPU", ""), ("VK", "Vulkan", "")]
