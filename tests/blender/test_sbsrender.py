"""End-to-end tests with the real sbsrender of Substance Designer / Automation Toolkit.

Skipped unless both are given (scripts/run_sbsrender_tests.sh sets them):
  SUBLENDER_SBSRENDER  path of the sbsrender executable
  SUBLENDER_E2E_SBSAR  real .sbsar files, separated by os.pathsep
"""
import hashlib
import os
import tempfile
import unittest

import bpy

from sublender import async_loop, consts, formatting, globalvar, preference, render, sbsar_import
from sublender.parser.sbsarlite import SBSARTypeEnum
from sublender.render import sublender_library
from sublender.render.texture_render_base import RenderTextureBase
from sublender.scene_importer.sublender_ot_import_graph import SublenderOTImportGraph
from tests.blender import helpers

SBSRENDER = os.environ.get("SUBLENDER_SBSRENDER", "")
SBSAR_FILES = [p for p in os.environ.get("SUBLENDER_E2E_SBSAR", "").split(os.pathsep) if p]
ENABLED = bool(SBSRENDER and SBSAR_FILES)
SKIP_REASON = "set SUBLENDER_SBSRENDER and SUBLENDER_E2E_SBSAR to run (scripts/run_sbsrender_tests.sh)"

TEMPLATE = "pbr_metallic_roughness.json"


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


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
    def __init__(self):
        Collector.__init__(self)
        # Class level list in RenderTextureBase, keep it per instance
        self.process_list = []


class FakePreviewRenderer(Collector):
    engine = "eevee"
    invert_normal = False
    cloth_template = False
    preset_name = ""
    library_uid = ""

    def __init__(self):
        Collector.__init__(self)
        self.process_list = []


for _name in ("render_map", "render_graph", "run_async", "import_graph_to_library"):
    setattr(FakePreviewRenderer, _name, sublender_library.SublenderOTRenderPreviewAsync.__dict__[_name])
del _name


def run(coroutine):
    return async_loop.get_loop().run_until_complete(coroutine)


def pick_input_for(graph, output_uid):
    """A float input which changes the given output and is not a technical one."""
    for m_input in graph.inputs:
        if m_input.identifier.startswith("$") or m_input.type != SBSARTypeEnum.FLOAT1:
            continue
        if m_input.alteroutputs and output_uid in m_input.alteroutputs:
            return m_input
    return None


@unittest.skipUnless(ENABLED, SKIP_REASON)
class SbsrenderTextureTest(unittest.TestCase):
    """Import a real sbsar, render its textures with sbsrender and load them into the material."""

    def setUp(self):
        self.preferences = preference.get_preferences()
        self.preferences.sbs_render = SBSRENDER
        self.preferences.output_size_x = "8"  # 256 x 256 keeps the test fast
        self.preferences.output_size_lock = True
        self.preferences.rerender_affected_texture = True
        settings = bpy.context.scene.sublender_settings
        # Changing a parameter must not start the modal operator, the test drives the rendering
        settings.live_update = False
        settings.importing_graphs.clear()

    def tearDown(self):
        bpy.context.scene.sublender_settings.importing_graphs.clear()
        helpers.cleanup()
        for image in list(bpy.data.images):
            bpy.data.images.remove(image)

    def import_material(self, path):
        package = run(sbsar_import.load_sbsar_to_dict_async(path))
        self.assertIsNotNone(package, "failed to parse {}".format(path))
        graph = package.graphs[0]
        item = bpy.context.scene.sublender_settings.importing_graphs.add()
        item.graph_url = graph.pkgUrl
        item.material_name = os.path.splitext(os.path.basename(path))[0]
        item.package_path = path
        item.material_template = TEMPLATE
        item.assign_to_selection = False
        operator = FakeImportOperator()
        self.assertTrue(operator.import_one_graph(bpy.context, item), operator.reports)
        material = bpy.data.materials[item.material_name]
        return graph, item, material

    def enabled_outputs(self, material):
        clss_info = globalvar.graph_clss[formatting.gen_clss_name(material.sublender.graph_url)]
        settings = getattr(material, formatting.gen_clss_name(material.sublender.graph_url))
        return [
            output
            for output in clss_info.output_info.list
            if getattr(settings, formatting.sb_output_to_prop(output.name))
        ]

    def check_textures(self, material, size):
        target_dir = render.texture_output_dir(material.name)
        outputs = self.enabled_outputs(material)
        self.assertTrue(outputs, "the template enabled no output")
        for output in outputs:
            with self.subTest(output=output.name):
                path = os.path.join(target_dir, output.name + ".png")
                self.assertTrue(os.path.exists(path), path)
                image = bpy.data.images.get(formatting.gen_image_name(material.name, output))
                self.assertIsNotNone(image, "texture of {} not loaded".format(output.name))
                self.assertEqual(os.path.normpath(bpy.path.abspath(image.filepath)), os.path.normpath(path))
                self.assertEqual(tuple(image.size), size)
                if output.usages and output.usages[0] in consts.usage_color_dict:
                    self.assertEqual(image.colorspace_settings.name, "sRGB")
                else:
                    self.assertEqual(image.colorspace_settings.name, "Non-Color")
                if output.usages:
                    node = material.node_tree.nodes.get(output.usages[0])
                    self.assertIsNotNone(node, "no image node for {}".format(output.usages[0]))
                    self.assertEqual(node.image, image)
        return outputs

    def test_import_and_render(self):
        for path in SBSAR_FILES:
            with self.subTest(sbsar=os.path.basename(path)):
                graph, item, material = self.import_material(path)
                renderer = FakeTextureRenderer()
                run(renderer.do_import_graph(self.preferences, item))
                self.assertEqual(renderer.errors(), [])
                usages = {o.usages[0] for o in self.check_textures(material, (256, 256)) if o.usages}
                # The usual PBR outputs of the template are all connected
                self.assertTrue({"baseColor", "normal", "roughness"} <= usages, usages)
                helpers.cleanup()

    def test_changed_parameter_renders_affected_outputs_only(self):
        path = SBSAR_FILES[0]
        graph, item, material = self.import_material(path)
        renderer = FakeTextureRenderer()
        run(renderer.do_import_graph(self.preferences, item))
        outputs = self.check_textures(material, (256, 256))
        by_usage = {o.usages[0]: o for o in outputs if o.usages}
        base_color = by_usage["baseColor"]
        m_input = pick_input_for(graph, base_color.uid)
        if m_input is None:
            self.skipTest("no float input of {} changes the base color".format(graph.pkgUrl))

        target_dir = render.texture_output_dir(material.name)
        before = {o.name: file_hash(os.path.join(target_dir, o.name + ".png")) for o in outputs}
        mtimes = {o.name: os.stat(os.path.join(target_dir, o.name + ".png")).st_mtime_ns for o in outputs}

        settings = getattr(material, formatting.gen_clss_name(graph.pkgUrl))
        current = getattr(settings, m_input.prop)
        low, high = m_input.min if m_input.min is not None else 0.0, m_input.max if m_input.max is not None else 1.0
        new_value = low if abs(current - low) > abs(current - high) else high
        setattr(settings, m_input.prop, new_value)
        self.assertTrue(settings.is_property_set(m_input.prop))

        renderer = FakeTextureRenderer()
        renderer.material_name = material.name
        run(renderer.do_update_texture(self.preferences, "", {m_input.uid}))
        self.assertEqual(renderer.errors(), [])
        self.check_textures(material, (256, 256))

        base_path = os.path.join(target_dir, base_color.name + ".png")
        self.assertNotEqual(file_hash(base_path), before[base_color.name], "{} had no effect".format(m_input.identifier))
        for output in outputs:
            if output.uid not in m_input.alteroutputs:
                path = os.path.join(target_dir, output.name + ".png")
                self.assertEqual(os.stat(path).st_mtime_ns, mtimes[output.name], "{} rendered again".format(output.name))

    def test_output_size_unlocked(self):
        graph, item, material = self.import_material(SBSAR_FILES[0])
        settings = getattr(material, formatting.gen_clss_name(graph.pkgUrl))
        setattr(settings, consts.output_size_lock, False)
        setattr(settings, consts.output_size_x, "9")
        setattr(settings, consts.output_size_y, "7")
        renderer = FakeTextureRenderer()
        run(renderer.do_import_graph(self.preferences, item))
        self.assertEqual(renderer.errors(), [])
        self.check_textures(material, (512, 128))

    def test_render_one_texture(self):
        graph, item, material = self.import_material(SBSAR_FILES[0])
        renderer = FakeTextureRenderer()
        run(renderer.do_import_graph(self.preferences, item))
        normal = next(o for o in self.enabled_outputs(material) if o.usages and o.usages[0] == "normal")
        path = os.path.join(render.texture_output_dir(material.name), normal.name + ".png")
        os.remove(path)
        renderer = FakeTextureRenderer()
        renderer.material_name = material.name
        run(renderer.do_update_texture(self.preferences, normal.name, ""))
        self.assertEqual(renderer.errors(), [])
        self.assertTrue(os.path.exists(path))

    def test_failed_render_is_reported(self):
        graph, item, material = self.import_material(SBSAR_FILES[0])
        material.sublender.package_path = os.path.join(tempfile.mkdtemp(), "missing.sbsar")
        renderer = FakeTextureRenderer()
        run(renderer.do_import_graph(self.preferences, item))
        self.assertTrue(renderer.errors())


@unittest.skipUnless(ENABLED, SKIP_REASON)
class LibraryPreviewTest(unittest.TestCase):
    """Import a real sbsar to the library: sbsrender + a background Blender rendering the preview ball."""

    def setUp(self):
        self.library_dir = tempfile.mkdtemp(prefix="sublender_library_")
        self.preferences = preference.get_preferences()
        self.preferences.sbs_render = SBSRENDER
        self.preferences.library_path = self.library_dir
        sublender_library.load_library()
        sublender_library.ensure_library()

    def tearDown(self):
        globalvar.library = {"materials": {}, "version": "0.1.1"}
        helpers.cleanup()

    def import_to_library(self, engine):
        path = SBSAR_FILES[0]
        package = run(sbsar_import.load_sbsar_to_dict_async(path))
        graph = package.graphs[0]
        renderer = FakePreviewRenderer()
        renderer.engine = engine
        importing = {
            "package_path": path,
            "graph_url": graph.pkgUrl,
            "category": "Test",
            "presets": [],
        }
        run(renderer.import_graph_to_library(bpy.context, sublender_library.get_sublender_library_render_dir(), importing))
        self.assertEqual(renderer.errors(), [])
        return graph

    def check_library(self, graph):
        materials = globalvar.library["materials"]
        self.assertEqual(len(materials), 1)
        material = next(iter(materials.values()))
        self.assertEqual(material["pkg_url"], graph.pkgUrl)
        self.assertTrue(os.path.exists(material["preview"]))
        self.assertGreater(os.path.getsize(material["preview"]), 1000)
        self.assertTrue(os.path.exists(material["sbsar_path"]))
        # The preview is an actual image of the rendered ball
        image = bpy.data.images.load(material["preview"])
        try:
            self.assertGreater(image.size[0], 0)
            pixels = list(image.pixels[:])
            self.assertGreater(max(pixels) - min(pixels), 0.05, "preview is a flat color")
        finally:
            bpy.data.images.remove(image)
        render_dir = sublender_library.get_sublender_library_render_dir()
        for usage in sublender_library.default_usage_list:
            self.assertTrue(os.path.exists(os.path.join(render_dir, usage + ".png")), usage)

    def test_eevee_preview(self):
        self.check_library(self.import_to_library("eevee"))

    def test_cycles_preview(self):
        self.check_library(self.import_to_library("cycles"))
