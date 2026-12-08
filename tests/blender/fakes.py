"""Stand-ins for the operators, so tests drive importing and rendering without modal operators."""
from sublender import async_loop
from sublender.render import sublender_library
from sublender.render.texture_render_base import RenderTextureBase
from sublender.scene_importer.sublender_ot_import_graph import SublenderOTImportGraph

TEMPLATE = "pbr_metallic_roughness.json"


class Collector:
    """Report sink shared by the fake operators."""

    def __init__(self):
        self.reports = []

    def report(self, level, message):
        self.reports.append((set(level), message))

    def errors(self):
        return [message for level, message in self.reports if "ERROR" in level]


class FakeImportOperator(Collector):
    use_same_config = False
    material_template = TEMPLATE


for _name in (
        "import_one_graph",
        "find_sbs_graph",
        "build_material",
        "apply_to_selected_object",
        "apply_visible_if_setting",
        "apply_template_to_material",
        "enable_all_output",
        "inflate_material_by_template",
):
    setattr(FakeImportOperator, _name, SublenderOTImportGraph.__dict__[_name])
del _name


class FakeTextureRenderer(Collector, RenderTextureBase):
    pass


class FakePreviewRenderer(Collector):
    engine = "eevee"
    invert_normal = False
    cloth_template = False
    preset_name = ""
    library_uid = ""


for _name in ("render_map", "render_graph", "_render_preview", "_render_maps_with_engine", "run_async",
              "import_graph_to_library"):
    setattr(FakePreviewRenderer, _name, sublender_library.SublenderOTRenderPreviewAsync.__dict__[_name])
del _name


def run(coroutine):
    return async_loop.get_loop().run_until_complete(coroutine)
