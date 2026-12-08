bl_info = {
    "name": "Sublender",
    "author": "xVanTuring(@foxmail.com)",
    "blender": (3, 3, 0),
    "version": (2, 2, 0),
    "location": "View3D > Properties > Sublender",
    "description": "An add-on for sbsar",
    "tracker_url": "https://github.com/xVanTuring/sublender/issues",
    "category": "Material",
}
import logging

import bpy
from bpy.app.handlers import persistent

from . import wheels

wheels.load_wheels()

from . import globalvar

log = logging.getLogger(__name__)
if not log.handlers:
    # Only configure the add-on's own logger, never the root logger of Blender
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(name)s %(levelname)s %(message)s"))
    log.addHandler(_handler)
    log.setLevel(logging.INFO)
    log.propagate = False

saved = False


@persistent
def on_load_pre(_):
    """Remove all classes and global states generated for the previous file"""
    from . import async_loop, property_group
    from .render import sre_engine

    # Renders of the previous file must not continue in the next one
    async_loop.cancel_all_tasks()
    # Its materials are gone: the packages loaded in the Substance engine for them too
    sre_engine.forget_instances()
    property_group.unregister_all()
    globalvar.clear()


@persistent
def on_load_post(_):
    from .props.scene import get_scene_setting

    if bpy.app.background:
        # Modal operators don't run in background mode, nothing to initialize
        return
    if bpy.data.filepath != "" and get_scene_setting().uuid != "":
        bpy.ops.sublender.init_async(pop_import=False)


@persistent
def on_save_pre(_):
    global saved
    if bpy.data.filepath == "":
        saved = False


@persistent
def on_save_post(_):
    from . import utils

    global saved
    if saved:
        return
    saved = True
    utils.refresh_panel(bpy.context)


_handlers = (
    (bpy.app.handlers.load_pre, on_load_pre),
    (bpy.app.handlers.save_pre, on_save_pre),
    (bpy.app.handlers.save_post, on_save_post),
    (bpy.app.handlers.load_post, on_load_post),
)


def register():
    """Late-loads and registers the Blender-dependent submodules."""
    from . import (
        workflow,
        props,
        library_importer,
        scene_importer,
        preference,
        async_loop,
        render,
        operators,
        ui,
    )

    globalvar.version = bl_info["version"]
    log.info("register: starting")
    workflow.load_material_workflows()
    preference.register()
    render.register()

    async_loop.setup_asyncio_executor()
    async_loop.register()
    library_importer.register()
    scene_importer.register()
    props.register()
    operators.register()
    ui.register()
    render.sublender_library.ensure_library()
    render.sublender_library.load_library()
    for handler_list, handler in _handlers:
        if handler not in handler_list:
            handler_list.append(handler)
    log.info("register: done")


def unregister():
    from . import (
        props,
        library_importer,
        scene_importer,
        preference,
        async_loop,
        render,
        operators,
        ui,
        utils,
        property_group,
    )

    for handler_list, handler in _handlers:
        if handler in handler_list:
            handler_list.remove(handler)

    property_group.unregister_all()
    globalvar.clear()

    ui.unregister()
    async_loop.unregister()
    render.unregister()
    scene_importer.unregister()
    library_importer.unregister()
    props.unregister()
    operators.unregister()
    utils.unregister()
    preference.unregister()
