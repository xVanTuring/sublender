import bpy

from . import workflow, material, image, startup

mod_list = [workflow, material, image, startup]


def register():
    for mod in mod_list:
        mod.register()


def unregister():
    for mod in mod_list:
        mod.unregister()
