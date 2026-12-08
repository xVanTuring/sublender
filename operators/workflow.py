import bpy

from .base import SublenderBaseOperator
from .. import utils, workflow, consts, globalvar, formatting


class SublenderOTApplyWorkflow(SublenderBaseOperator, bpy.types.Operator):
    bl_idname = "sublender.apply_workflow"
    bl_label = "Apply Workflow"
    bl_description = "Apply Workflow, this will remove all existing nodes"

    def execute(self, context):
        material_inst = utils.find_active_material(context)
        if material_inst is None:
            return {"CANCELLED"}
        mat_setting = material_inst.sublender
        workflow_name: str = mat_setting.material_template
        self.report({"INFO"}, "Inflating material {0}".format(material_inst.name))

        material_template = globalvar.material_templates.get(
            mat_setting.material_template
        )
        clss_name = formatting.gen_clss_name(mat_setting.graph_url)
        clss_info = globalvar.graph_clss.get(clss_name)
        if clss_info is None or (workflow_name != consts.CUSTOM and material_template is None):
            self.report({"WARNING"}, "The graph or the workflow of {} is not loaded".format(material_inst.name))
            return {"CANCELLED"}
        output_info_usage: dict = clss_info.output_info.usage
        graph_setting = getattr(material_inst, clss_name)

        setattr(graph_setting, consts.SBS_CONFIGURED, False)
        if workflow_name != consts.CUSTOM:
            for template_texture in material_template["texture"]:
                if output_info_usage.get(template_texture) is not None:
                    name = output_info_usage.get(template_texture)[0]
                    setattr(graph_setting, formatting.sb_output_to_prop(name), True)
            workflow.inflate_template(material_inst, workflow_name, True)
        else:
            for output_info in clss_info.output_info.list:
                setattr(
                    graph_setting,
                    formatting.sb_output_to_prop(output_info.name),
                    True,
                )
        setattr(graph_setting, consts.SBS_CONFIGURED, True)
        bpy.ops.sublender.render_texture_async(texture_name="")
        return {"FINISHED"}


cls_list = [SublenderOTApplyWorkflow]


def register():
    for cls in cls_list:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(cls_list):
        bpy.utils.unregister_class(cls)
