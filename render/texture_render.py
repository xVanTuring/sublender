import asyncio
import datetime
import logging

import bpy
from bpy.props import StringProperty, BoolProperty

from .texture_render_base import RenderTextureBase
from .. import utils, async_loop, preference, globalvar
from ..props.scene import get_scene_setting, ImportingGraphItem

log = logging.getLogger(__name__)


class SublenderOTRenderTexture(
    async_loop.AsyncModalOperatorMixin, RenderTextureBase, bpy.types.Operator
):
    bl_idname = "sublender.render_texture_async"
    bl_label = "Render Texture"
    bl_description = "Render Texture"

    issused_by_importing: BoolProperty(default=False)
    """
    render issused by importing graph
    """
    package_paths: StringProperty()
    """
    required when importing graph
    """

    texture_name: StringProperty(default="")
    """
    require when update existing material(after importing)
    """

    input_id: StringProperty(default="")

    def clean(self, context):
        self.do_clean()

    def invoke(self, context, event):
        if self.issused_by_importing:
            self.task_id = self.package_paths
        else:
            material_inst = utils.find_active_material(context)
            if material_inst is None:
                self.report({"WARNING"}, "No material is selected or given")
                return {"CANCELLED"}
            self.material_name = material_inst.name
            self.task_id = self.material_name
        return async_loop.AsyncModalOperatorMixin.invoke(self, context, event)

    async def _import_graph(self, context):
        preferences = preference.get_preferences()
        importing_graph_items: list[ImportingGraphItem] = get_scene_setting(context).importing_graphs
        start = datetime.datetime.now()
        for importing_graph in importing_graph_items:
            await self.do_import_graph(preferences, importing_graph)
        end = datetime.datetime.now()
        log.debug("Import Graph Completed in {} seconds".format(end - start))
        self.report(
            {"INFO"},
            "Render Done! Time spent: {0}s.".format((end - start).total_seconds()),
        )

    async def _update_texture(self, _):
        preferences = preference.get_preferences()
        input_ids = {self.input_id}

        if self.texture_name == "":
            # Debounce: every change of a parameter starts this operator, only the last request
            # within render_delay renders, with the inputs changed by all of them.
            key = self.material_name
            request_id = globalvar.render_request_counter.get(key, 0) + 1
            globalvar.render_request_counter[key] = request_id
            globalvar.render_pending_inputs.setdefault(key, set()).add(self.input_id)
            await asyncio.sleep(preferences.render_delay)
            if globalvar.render_request_counter.get(key) != request_id:
                return
            input_ids = globalvar.render_pending_inputs.pop(key, {self.input_id})

        self.report({"INFO"}, "Starting Render")
        start = datetime.datetime.now()

        await self.do_update_texture(preferences, self.texture_name, input_ids)
        end = datetime.datetime.now()
        self.report(
            {"INFO"},
            "Render Done! Time spent: {0}s.".format((end - start).total_seconds()),
        )

    async def render_texture_async(self, context):
        import traceback

        log.debug("SublenderOTRenderTexture.async_execute starting")
        try:
            log.debug("self.importing_graph is %s", self.issused_by_importing)
            if self.issused_by_importing:
                await self._import_graph(context)
            else:
                await self._update_texture(context)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 - report every failure instead of failing silently
            log.error("Rendering failed: %s\n%s", e, traceback.format_exc())
            self.report({"ERROR"}, "Rendering failed: {}".format(e))

    async def async_execute(self, context):
        await self.render_texture_async(context)


def register():
    bpy.utils.register_class(SublenderOTRenderTexture)


def unregister():
    bpy.utils.unregister_class(SublenderOTRenderTexture)
