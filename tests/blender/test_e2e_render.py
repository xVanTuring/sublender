"""End-to-end tests with the real renderers: sbsrender and the Substance 3D Integration Tools.

Each renderer runs only when given (scripts/run_e2e_tests.sh sets what it finds):
  SUBLENDER_SBSRENDER  path of the sbsrender executable
  SUBLENDER_SRE_PATH   folder of the Substance 3D Integration Tools (substance_remote_engine)
  SUBLENDER_E2E_SBSAR  real .sbsar files, separated by os.pathsep (required by both)
"""
import hashlib
import os
import shutil
import tempfile
import unittest

import bpy

from sublender import consts, formatting, globalvar, preference, render, sbsar_import
from sublender.parser.sbsarlite import SBSARTypeEnum
from sublender.render import backend, sre_engine, sublender_library
from tests.blender import helpers
from tests.blender.fakes import TEMPLATE, FakeImportOperator, FakePreviewRenderer, FakeTextureRenderer, run

SBSRENDER = os.environ.get("SUBLENDER_SBSRENDER", "")
SRE_PATH = os.environ.get("SUBLENDER_SRE_PATH", "")
SBSAR_FILES = [p for p in os.environ.get("SUBLENDER_E2E_SBSAR", "").split(os.pathsep) if p]
SBSRENDER_ENABLED = bool(SBSRENDER and SBSAR_FILES)
SRE_ENABLED = bool(SRE_PATH and SBSAR_FILES)
SKIP_SBSRENDER = "set SUBLENDER_SBSRENDER and SUBLENDER_E2E_SBSAR to run (scripts/run_e2e_tests.sh)"
SKIP_SRE = "set SUBLENDER_SRE_PATH and SUBLENDER_E2E_SBSAR to run (scripts/run_e2e_tests.sh)"


def tearDownModule():
    # Stop the engine started by the tests
    sre_engine.shutdown()


def use_backend(preferences, name):
    preferences.render_backend = name
    if name == backend.SBSRENDER:
        preferences.sbs_render = SBSRENDER
    else:
        preferences.sre_path = SRE_PATH
        # The GPU engine renders exactly like sbsrender, CPU differs a little
        preferences.sre_engine = consts.sre_engine_items[0][0]


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def pick_input_for(graph, output_uid):
    """A float input which changes the given output and is not a technical one."""
    for m_input in graph.inputs:
        if m_input.identifier.startswith("$") or m_input.type != SBSARTypeEnum.FLOAT1:
            continue
        if m_input.alteroutputs and output_uid in m_input.alteroutputs:
            return m_input
    return None


class MaterialHelpers:
    backend = ""

    def setUp(self):
        self.preferences = preference.get_preferences()
        use_backend(self.preferences, self.backend)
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


class TextureCases(MaterialHelpers):
    """Import a real sbsar, render its textures and load them into the material."""

    def test_import_and_render(self):
        for path in SBSAR_FILES:
            with self.subTest(sbsar=os.path.basename(path)):
                graph, item, material = self.import_material(path)
                renderer = FakeTextureRenderer()
                run(renderer.do_import_graph(self.preferences, item.material_name))
                self.assertEqual(renderer.errors(), [])
                usages = {o.usages[0] for o in self.check_textures(material, (256, 256)) if o.usages}
                # The usual PBR outputs of the template are all connected
                self.assertTrue({"baseColor", "normal", "roughness"} <= usages, usages)
                helpers.cleanup()

    def test_changed_parameter_renders_affected_outputs_only(self):
        path = SBSAR_FILES[0]
        graph, item, material = self.import_material(path)
        renderer = FakeTextureRenderer()
        run(renderer.do_import_graph(self.preferences, item.material_name))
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
        run(renderer.do_import_graph(self.preferences, item.material_name))
        self.assertEqual(renderer.errors(), [])
        self.check_textures(material, (512, 128))

    def test_render_one_texture(self):
        graph, item, material = self.import_material(SBSAR_FILES[0])
        renderer = FakeTextureRenderer()
        run(renderer.do_import_graph(self.preferences, item.material_name))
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
        run(renderer.do_import_graph(self.preferences, item.material_name))
        self.assertTrue(renderer.errors())


class LibraryCases:
    """Import a real sbsar to the library: render its maps, then a background Blender renders the ball."""

    backend = ""

    def setUp(self):
        self.library_dir = tempfile.mkdtemp(prefix="sublender_library_")
        self.preferences = preference.get_preferences()
        use_backend(self.preferences, self.backend)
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


@unittest.skipUnless(SBSRENDER_ENABLED, SKIP_SBSRENDER)
class SbsrenderTextureTest(TextureCases, unittest.TestCase):
    backend = backend.SBSRENDER


@unittest.skipUnless(SRE_ENABLED, SKIP_SRE)
class SreTextureTest(TextureCases, unittest.TestCase):
    backend = backend.SRE

    def test_parameters_stay_loaded(self):
        """The second render of a material sends the changed value only."""
        graph, item, material = self.import_material(SBSAR_FILES[0])
        renderer = FakeTextureRenderer()
        run(renderer.do_import_graph(self.preferences, item.material_name))
        session = sre_engine.get_session()
        instance = session.instances[material.name]
        before = dict((k, v.get("value")) for k, v in instance.graphs[graph.pkgUrl].inputs.items())

        base_color = next(o for o in self.enabled_outputs(material) if o.usages and o.usages[0] == "baseColor")
        m_input = pick_input_for(graph, base_color.uid)
        if m_input is None:
            self.skipTest("no float input changes the base color")
        settings = getattr(material, formatting.gen_clss_name(graph.pkgUrl))
        setattr(settings, m_input.prop, (m_input.max if m_input.max is not None else 1.0))
        renderer = FakeTextureRenderer()
        renderer.material_name = material.name
        run(renderer.do_update_texture(self.preferences, "", {m_input.uid}))
        self.assertEqual(renderer.errors(), [])
        self.assertIs(session.instances[material.name], instance, "the package was loaded again")
        after = dict((k, v.get("value")) for k, v in instance.graphs[graph.pkgUrl].inputs.items())
        self.assertEqual({k for k in after if after[k] != before[k]}, {m_input.identifier})


@unittest.skipUnless(SBSRENDER_ENABLED, SKIP_SBSRENDER)
class SbsrenderLibraryPreviewTest(LibraryCases, unittest.TestCase):
    backend = backend.SBSRENDER


@unittest.skipUnless(SRE_ENABLED, SKIP_SRE)
class SreLibraryPreviewTest(LibraryCases, unittest.TestCase):
    backend = backend.SRE


def png_bit_depth(path):
    with open(path, "rb") as f:
        return f.read(25)[24]


def mean_difference(path_a, path_b):
    """Mean absolute difference of the pixels of two images of the same size, in 0..1."""
    a = bpy.data.images.load(path_a)
    b = bpy.data.images.load(path_b)
    try:
        if tuple(a.size) != tuple(b.size):
            return 1.0
        pixels_a, pixels_b = a.pixels[:], b.pixels[:]
        # Every 7th value is enough and keeps it fast
        pairs = list(zip(pixels_a[::7], pixels_b[::7]))
        return sum(abs(x - y) for x, y in pairs) / len(pairs)
    finally:
        bpy.data.images.remove(a)
        bpy.data.images.remove(b)


@unittest.skipUnless(SBSRENDER_ENABLED and SRE_ENABLED, "needs both sbsrender and the Integration Tools")
class SameResultTest(MaterialHelpers, unittest.TestCase):
    """Both renderers make the same textures, the user's values and the package defaults included."""

    backend = backend.SBSRENDER

    def render_all(self, backend_name, material_name):
        use_backend(self.preferences, backend_name)
        renderer = FakeTextureRenderer()
        run(renderer.do_import_graph(self.preferences, material_name))
        self.assertEqual(renderer.errors(), [])

    def test_same_textures(self):
        for path in SBSAR_FILES:
            with self.subTest(sbsar=os.path.basename(path)):
                graph, item, material = self.import_material(path)
                m_input = next((i for i in graph.inputs if i.type == SBSARTypeEnum.FLOAT1
                                and not i.identifier.startswith("$") and i.max is not None), None)
                if m_input is not None:
                    settings = getattr(material, formatting.gen_clss_name(graph.pkgUrl))
                    setattr(settings, m_input.prop, m_input.max)
                target_dir = render.texture_output_dir(material.name)
                self.render_all(backend.SBSRENDER, material.name)
                reference = tempfile.mkdtemp(prefix="sublender_sbsrender_")
                outputs = self.enabled_outputs(material)
                for output in outputs:
                    shutil.copy(os.path.join(target_dir, output.name + ".png"), reference)
                self.render_all(backend.SRE, material.name)
                differences = {}
                for output in outputs:
                    a = os.path.join(reference, output.name + ".png")
                    b = os.path.join(target_dir, output.name + ".png")
                    differences[output.name] = (round(mean_difference(a, b), 4), png_bit_depth(a), png_bit_depth(b))
                print("\n", os.path.basename(path), differences)
                self.assertTrue(all(d[0] < 0.01 for d in differences.values()), differences)
                helpers.cleanup()
                for image in list(bpy.data.images):
                    bpy.data.images.remove(image)
