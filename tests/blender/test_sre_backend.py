"""Rendering with the Substance 3D Integration Tools, against a fake engine (tests/fixtures/fake_sre.py)."""
import os
import tempfile
import unittest

import bpy

from sublender import consts, formatting, globalvar, preference, render, sbsar_import
from sublender.parser import sbsarlite
from sublender.render import backend, sre_engine, sublender_library
from tests.blender import helpers
from tests.blender.fakes import TEMPLATE, FakeImportOperator, FakePreviewRenderer, FakeTextureRenderer, run
from tests.blender.helpers import prop
from tests.fixtures import fake_sre, samples

OP_LOAD, OP_UPDATE, OP_RENDER = 20, 24, 25


def describe(path):
    return fake_sre.describe_package(sbsarlite.parse_doc(path))


class SreTestBase(unittest.TestCase):
    def setUp(self):
        self.engine = fake_sre.FakeSre(describe)
        sre_engine.shutdown()
        sre_engine._session = sre_engine.Session(port=self.engine.port)
        self.preferences = preference.get_preferences()
        self.saved = (self.preferences.render_backend, self.preferences.sre_path)
        self.preferences.render_backend = backend.SRE
        self.preferences.output_size_x = "5"
        self.preferences.output_size_lock = True
        self.preferences.rerender_affected_texture = True
        settings = bpy.context.scene.sublender_settings
        settings.live_update = False
        settings.importing_graphs.clear()
        self.package_dir = tempfile.mkdtemp(prefix="sublender_sre_")
        self.package = samples.make_sbsar(samples.SINGLE_GRAPH_XML, self.package_dir)

    def tearDown(self):
        sre_engine.shutdown()
        self.engine.stop()
        self.preferences.render_backend, self.preferences.sre_path = self.saved
        bpy.context.scene.sublender_settings.importing_graphs.clear()
        helpers.cleanup()
        for image in list(bpy.data.images):
            bpy.data.images.remove(image)


class SreTextureTest(SreTestBase):
    def import_material(self, name="Wood"):
        package = run(sbsar_import.load_sbsar_to_dict_async(self.package))
        graph = package.graphs[0]
        item = bpy.context.scene.sublender_settings.importing_graphs.add()
        item.graph_url = graph.pkgUrl
        item.material_name = name
        item.package_path = self.package
        item.material_template = TEMPLATE
        item.assign_to_selection = False
        operator = FakeImportOperator()
        self.assertTrue(operator.import_one_graph(bpy.context, item), operator.reports)
        material = bpy.data.materials[name]
        renderer = FakeTextureRenderer()
        run(renderer.do_import_graph(self.preferences, name))
        self.assertEqual(renderer.errors(), [])
        return graph, material

    def settings(self, material):
        return getattr(material, formatting.gen_clss_name(material.sublender.graph_url))

    def update(self, material, input_ids):
        renderer = FakeTextureRenderer()
        renderer.material_name = material.name
        run(renderer.do_update_texture(self.preferences, "", input_ids))
        return renderer

    def enabled_outputs(self, material):
        clss_info = globalvar.graph_clss[formatting.gen_clss_name(material.sublender.graph_url)]
        return [o for o in clss_info.output_info.list
                if getattr(self.settings(material), formatting.sb_output_to_prop(o.name))]

    def last_render(self):
        request = self.engine.operations(OP_RENDER)[-1]["data"]["render"]
        return {o["identifier"] for o in request["outputs"] if o["enabled"]}

    def test_import_renders_and_loads_textures(self):
        graph, material = self.import_material()
        target_dir = render.texture_output_dir(material.name)
        outputs = self.enabled_outputs(material)
        self.assertTrue(outputs)
        self.assertEqual(self.last_render(), {o.name for o in outputs})
        for output in outputs:
            path = os.path.join(target_dir, output.name + ".png")
            self.assertTrue(os.path.exists(path), path)
            image = bpy.data.images.get(formatting.gen_image_name(material.name, output))
            self.assertIsNotNone(image)
            self.assertEqual(tuple(image.size), (32, 32))
            if output.usages:
                self.assertEqual(material.node_tree.nodes[output.usages[0]].image, image)
        # Nothing left in the folder the engine renders into
        self.assertEqual(os.listdir(os.path.join(target_dir, ".sre")), [])
        load = self.engine.operations(OP_LOAD)[0]["data"]["substance"]
        self.assertEqual(load["$outputsize"], [5, 5])

    def test_changed_input_sends_the_value_and_renders_affected_outputs(self):
        graph, material = self.import_material()
        setattr(self.settings(material), prop(samples.UID_TINT), (0.9, 0.1, 0.1))
        renderer = self.update(material, {samples.UID_TINT})
        self.assertEqual(renderer.errors(), [])
        updates = self.engine.operations(OP_UPDATE)
        self.assertEqual([u["data"]["input"]["identifier"] for u in updates], ["tint"])
        for got, expected in zip(updates[0]["data"]["input"]["value"], (0.9, 0.1, 0.1)):
            self.assertAlmostEqual(got, expected, places=5)
        # tint only changes the base color
        self.assertEqual(self.last_render(), {"basecolor"})
        self.assertEqual(len(self.engine.operations(OP_LOAD)), 1)

    def test_reset_value_sends_the_default_again(self):
        graph, material = self.import_material()
        settings = self.settings(material)
        setattr(settings, prop(samples.UID_ROUGHNESS), 0.9)
        self.update(material, {samples.UID_ROUGHNESS})
        settings.property_unset(prop(samples.UID_ROUGHNESS))
        self.update(material, {samples.UID_ROUGHNESS})
        values = [u["data"]["input"]["value"] for u in self.engine.operations(OP_UPDATE)]
        self.assertEqual(len(values), 2)
        self.assertAlmostEqual(values[0], 0.9, places=5)
        self.assertAlmostEqual(values[1], 0.25, places=5)

    def test_combo_toggle_and_image_values(self):
        graph, material = self.import_material()
        settings = self.settings(material)
        setattr(settings, prop(samples.UID_PATTERN), "$NUM:3")
        setattr(settings, prop(samples.UID_GLOSSY), False)
        mask = os.path.join(self.package_dir, "mask.png")
        fake_sre.write_png(mask, 2, 2, b"\xff\xff\xff\xff")
        setattr(settings, prop(samples.UID_MASK_IMAGE), mask)
        self.update(material, "")
        values = {u["data"]["input"]["identifier"]: u["data"]["input"]["value"]
                  for u in self.engine.operations(OP_UPDATE)}
        self.assertEqual(values, {"pattern": 3, "glossy": 0, "mask_image": mask})

    def test_missing_image_renders_without_it(self):
        graph, material = self.import_material()
        setattr(self.settings(material), prop(samples.UID_MASK_IMAGE), os.path.join(self.package_dir, "gone.png"))
        renderer = self.update(material, "")
        self.assertEqual(renderer.errors(), [])
        # The engine has no image already: nothing to send
        self.assertEqual(self.engine.operations(OP_UPDATE), [])

    def test_deleted_material_is_removed_from_the_engine(self):
        graph, first = self.import_material("First")
        graph, second = self.import_material("Second")
        bpy.data.materials.remove(first)
        self.update(second, "")
        self.assertEqual(len(self.engine.substances), 1)

    def test_unlocked_output_size(self):
        graph, material = self.import_material()
        settings = self.settings(material)
        setattr(settings, consts.output_size_lock, False)
        setattr(settings, consts.output_size_x, "6")
        setattr(settings, consts.output_size_y, "4")
        self.update(material, "")
        updates = [u["data"]["input"] for u in self.engine.operations(OP_UPDATE)]
        self.assertEqual([(u["identifier"], u["value"]) for u in updates], [("$outputsize", [6, 4])])
        image = bpy.data.images.get(formatting.gen_image_name(material.name, self.enabled_outputs(material)[0]))
        self.assertEqual(tuple(image.size), (64, 16))

    def test_render_one_texture(self):
        graph, material = self.import_material()
        renderer = FakeTextureRenderer()
        renderer.material_name = material.name
        run(renderer.do_update_texture(self.preferences, "normal", ""))
        self.assertEqual(renderer.errors(), [])
        self.assertEqual(self.last_render(), {"normal"})

    def test_materials_have_their_own_values(self):
        graph, first = self.import_material("First")
        graph, second = self.import_material("Second")
        setattr(self.settings(first), prop(samples.UID_ROUGHNESS), 0.8)
        self.update(first, {samples.UID_ROUGHNESS})
        self.update(second, {samples.UID_ROUGHNESS})
        # Two instances in the engine, the second one keeps the default
        self.assertEqual(len(self.engine.operations(OP_LOAD)), 2)
        self.assertEqual(len(self.engine.operations(OP_UPDATE)), 1)

    def test_engine_errors_are_reported(self):
        graph, material = self.import_material()
        self.engine.stop()
        self.preferences.sre_path = tempfile.mkdtemp()
        renderer = self.update(material, "")
        self.assertTrue(renderer.errors())
        self.assertIn("Integration Tools not found", renderer.errors()[0])

    def test_failed_output_is_reported(self):
        graph, material = self.import_material()
        self.engine.fail_outputs = {"basecolor"}
        renderer = self.update(material, "")
        self.assertEqual(renderer.errors(), ["Failed to render basecolor"])

    def test_new_file_removes_the_loaded_packages(self):
        graph, material = self.import_material()
        sre_engine.forget_instances()
        self.update(material, "")
        self.assertEqual(len(self.engine.substances), 1)
        self.assertEqual(len(self.engine.operations(OP_LOAD)), 2)


class SreLibraryTest(SreTestBase):
    def test_preview_maps(self):
        package = run(sbsar_import.load_sbsar_to_dict_async(self.package))
        graph = package.graphs[0]
        render_dir = tempfile.mkdtemp(prefix="sublender_render_")
        preset = sublender_library.preset_inputs_to_dicts(graph.presets["Rough"].inputs)
        build_list = [("basecolor", "baseColor"), ("normal", "normal"), ("roughness", "roughness")]
        renderer = FakePreviewRenderer()
        ok = run(renderer._render_maps_with_engine(self.package, graph.pkgUrl, graph, preset, build_list, render_dir))
        self.assertTrue(ok, renderer.reports)
        for _, usage in build_list:
            path = os.path.join(render_dir, usage + ".png")
            self.assertTrue(os.path.exists(path))
            self.assertEqual(fake_sre.png_size(path), (512, 512))
        updated = {u["data"]["input"]["identifier"] for u in self.engine.operations(OP_UPDATE)}
        self.assertEqual(updated, {"roughness", "pattern", "glossy", "tiling"})

        # The next preset of the same package: no new load, the previous preset values are undone
        ok = run(renderer._render_maps_with_engine(self.package, graph.pkgUrl, graph, [], build_list, render_dir))
        self.assertTrue(ok)
        self.assertEqual(len(self.engine.operations(OP_LOAD)), 1)
        reset = [u["data"]["input"] for u in self.engine.operations(OP_UPDATE)][len(updated):]
        self.assertEqual({u["identifier"] for u in reset}, {"roughness", "pattern", "glossy", "tiling"})


class BackendChoiceTest(unittest.TestCase):
    def setUp(self):
        self.preferences = preference.get_preferences()
        self.saved = (self.preferences.render_backend, self.preferences.sre_path)

    def tearDown(self):
        self.preferences.render_backend, self.preferences.sre_path = self.saved

    def test_automatic_uses_the_integration_tools_when_installed(self):
        tools = tempfile.mkdtemp()
        self.preferences.render_backend = backend.AUTO
        self.preferences.sre_path = tools
        self.assertEqual(backend.active_backend(self.preferences), backend.SBSRENDER)
        open(os.path.join(tools, consts.sre_binary_name), "w").close()
        self.assertEqual(backend.active_backend(self.preferences), backend.SRE)

    def test_explicit_choice(self):
        self.preferences.sre_path = tempfile.mkdtemp()
        self.preferences.render_backend = backend.SRE
        self.assertEqual(backend.active_backend(self.preferences), backend.SRE)
        self.preferences.render_backend = backend.SBSRENDER
        self.assertEqual(backend.active_backend(self.preferences), backend.SBSRENDER)

    def test_default_folder_is_the_one_of_adobe_installer(self):
        default = type(self.preferences).bl_rna.properties["sre_path"].default
        self.assertTrue(default.endswith("Substance3DIntegrationTools"), default)
