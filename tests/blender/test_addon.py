import json
import os
import tempfile
import unittest

import addon_utils
import bpy

import sublender
from sublender import (
    async_loop,
    consts,
    globalvar,
    parser,
    preference,
    property_group,
    sbsar_import,
    utils,
    workflow,
)
from sublender.render import command_line, sublender_library
from sublender.scene_importer.sublender_ot_import_graph import SublenderOTImportGraph
from tests.blender import helpers
from tests.blender.helpers import prop
from tests.fixtures import samples


class RegistrationTest(unittest.TestCase):
    def test_classes_registered(self):
        for idname in (
                "SUBLENDER_OT_render_texture_async",
                "SUBLENDER_OT_import_graph",
                "SUBLENDER_OT_import_sbsar",
                "SUBLENDER_OT_render_preview_async",
                "SUBLENDER_OT_apply_workflow",
                "SUBLENDER_PT_Main",
                "SUBLENDER_PT_Library",
        ):
            self.assertTrue(hasattr(bpy.types, idname), idname)
        self.assertTrue(hasattr(bpy.types.Scene, "sublender_settings"))
        self.assertTrue(hasattr(bpy.types.Material, "sublender"))

    def test_preferences_and_library(self):
        prefs = preference.get_preferences()
        self.assertIsNotNone(prefs)
        # run_blender_tests.sh points HOME to a temporary folder
        self.assertTrue(prefs.library_path.startswith(os.path.expanduser("~")))
        config = sublender_library.get_sublender_library_config_file()
        self.assertTrue(os.path.exists(config))
        with open(config, encoding="utf-8") as f:
            self.assertIn("materials", json.load(f))
        self.assertTrue(os.path.exists(sublender_library.get_sublender_library_render_dir("preview_template.blend")))

    def test_handlers_registered_once(self):
        self.assertEqual(bpy.app.handlers.load_pre.count(sublender.on_load_pre), 1)
        self.assertEqual(bpy.app.handlers.load_post.count(sublender.on_load_post), 1)

    def test_disable_and_enable_again(self):
        helpers.register_wood()
        addon_utils.disable("sublender", default_set=True)
        self.assertFalse(hasattr(bpy.types, "SUBLENDER_OT_render_texture_async"))
        self.assertFalse(hasattr(bpy.types.Material, helpers.clss_name_of(helpers.wood_graph())))
        self.assertNotIn(sublender.on_load_pre, bpy.app.handlers.load_pre)
        errors = []
        module = addon_utils.enable("sublender", default_set=True, handle_error=errors.append)
        self.assertIsNotNone(module, errors)
        self.assertEqual(errors, [])
        self.assertTrue(hasattr(bpy.types, "SUBLENDER_OT_render_texture_async"))
        self.assertEqual(bpy.app.handlers.load_pre.count(sublender.on_load_pre), 1)


class PropertyGroupTest(unittest.TestCase):
    def setUp(self):
        self.graph, self.clss_name, self.clss_info = helpers.register_wood()
        self.material = helpers.new_material("Wood", self.graph)
        self.settings = getattr(self.material, self.clss_name)

    def tearDown(self):
        helpers.cleanup()

    def rna(self, name):
        return self.settings.bl_rna.properties[name]

    def test_property_types(self):
        roughness = self.rna(prop(samples.UID_ROUGHNESS))
        self.assertEqual(roughness.type, "FLOAT")
        self.assertAlmostEqual(roughness.hard_min, 0.0)
        self.assertAlmostEqual(roughness.hard_max, 1.0)
        self.assertAlmostEqual(roughness.default, 0.25)

        tint = self.rna(prop(samples.UID_TINT))
        self.assertEqual(tint.subtype, "COLOR")
        self.assertEqual(tint.array_length, 3)

        glossy = self.rna(prop(samples.UID_GLOSSY))
        self.assertEqual(glossy.type, "BOOLEAN")
        self.assertTrue(glossy.default)

        pattern = self.rna(prop(samples.UID_PATTERN))
        self.assertEqual(pattern.type, "ENUM")
        self.assertEqual(pattern.default, "$NUM:2")
        self.assertEqual(len(pattern.enum_items), 3)

        tiling = self.rna(prop(samples.UID_TILING))
        self.assertEqual(tiling.type, "INT")
        self.assertEqual(tiling.array_length, 2)
        self.assertEqual(tiling.soft_min, 1)
        self.assertEqual(tiling.soft_max, 16)
        self.assertLess(tiling.hard_min, 1)
        self.assertEqual(tuple(getattr(self.settings, prop(samples.UID_TILING))), (2, 3))

        self.assertEqual(self.rna(prop(samples.UID_MASK_IMAGE)).subtype, "FILE_PATH")
        self.assertNotIn(prop(samples.UID_FONT), self.settings.bl_rna.properties.keys())
        self.assertEqual(self.rna("$randomseed").type, "INT")

        for name in ("sbo_basecolor", "sbo_format_basecolor", "sbo_dep_basecolor", "sbo_mask"):
            self.assertIn(name, self.settings.bl_rna.properties.keys())
        for name in (consts.output_size_x, consts.output_size_y, consts.output_size_lock, consts.SBS_CONFIGURED):
            self.assertIn(name, self.settings.bl_rna.properties.keys())

    def test_sub_panels_registered(self):
        self.assertEqual(len(globalvar.sub_panel_clss_list), len(self.clss_info.group_info.map))
        for clss in globalvar.sub_panel_clss_list:
            self.assertTrue(hasattr(bpy.types, clss.__name__))

    def test_unregister_all(self):
        panels = list(globalvar.sub_panel_clss_list)
        property_group.unregister_all()
        self.assertFalse(hasattr(bpy.types.Material, self.clss_name))
        self.assertEqual(globalvar.graph_clss, {})
        for clss in panels:
            self.assertFalse(hasattr(bpy.types, clss.__name__))
        # Registering again after cleanup works
        helpers.register_wood()
        self.assertTrue(hasattr(bpy.types.Material, self.clss_name))

    def test_load_pre_handler_cleans_up(self):
        sublender.on_load_pre(None)
        self.assertFalse(hasattr(bpy.types.Material, self.clss_name))
        self.assertEqual(globalvar.sub_panel_clss_list, [])

    def test_command_line_only_contains_changed_values(self):
        # Blender 5.0 removed dict access to bpy.props properties, changed values must still be found
        setattr(self.settings, prop(samples.UID_ROUGHNESS), 0.75)
        setattr(self.settings, prop(samples.UID_PATTERN), "$NUM:3")
        setattr(self.settings, prop(samples.UID_GLOSSY), False)
        setattr(self.settings, prop(samples.UID_TILING), (5, 6))
        params = []
        command_line.handle_input_list(self.settings, self.clss_info.input, params)
        values = [params[i + 1] for i, p in enumerate(params) if p == "--set-value"]
        self.assertIn("roughness@0.75", values)
        self.assertIn("pattern@3", values)
        self.assertIn("glossy@0", values)
        self.assertIn("tiling@5,6", values)
        self.assertFalse(any(v.startswith("tint@") for v in values))
        self.assertTrue(values[0].startswith("$outputsize@"))

    def test_output_size_lock(self):
        setattr(self.settings, consts.output_size_lock, True)
        setattr(self.settings, consts.output_size_x, "11")
        self.assertEqual(getattr(self.settings, consts.output_size_y), "11")
        setattr(self.settings, consts.output_size_lock, False)
        setattr(self.settings, consts.output_size_y, "8")
        params = []
        command_line.handle_input_list(self.settings, self.clss_info.input, params)
        self.assertIn("$outputsize@11,8", params)

    def test_reset_material(self):
        setattr(self.settings, prop(samples.UID_ROUGHNESS), 0.75)
        utils.reset_material(self.material)
        self.assertFalse(self.settings.is_property_set(prop(samples.UID_ROUGHNESS)))
        self.assertAlmostEqual(getattr(self.settings, prop(samples.UID_ROUGHNESS)), 0.25)

    def test_package_preset(self):
        values = sublender_library.preset_inputs_to_dicts(self.graph.presets["Rough"].inputs)
        json.dumps(values)  # stored in the library config
        globalvar.library["materials"]["wood_uid"] = {"presets": {"Rough": {"name": "Rough", "values": values}}}
        self.material.sublender.library_uid = "wood_uid"
        try:
            utils.apply_preset(self.material, "Rough")
        finally:
            del globalvar.library["materials"]["wood_uid"]
        self.assertAlmostEqual(getattr(self.settings, prop(samples.UID_ROUGHNESS)), 0.9, places=5)
        self.assertEqual(getattr(self.settings, prop(samples.UID_PATTERN)), "$NUM:3")
        self.assertFalse(getattr(self.settings, prop(samples.UID_GLOSSY)))
        self.assertEqual(tuple(getattr(self.settings, prop(samples.UID_TILING))), (4, 4))

    def test_saved_preset_round_trip(self):
        setattr(self.settings, prop(samples.UID_ROUGHNESS), 0.6)
        setattr(self.settings, prop(samples.UID_TINT), (0.2, 0.3, 0.4))
        setattr(self.settings, prop(samples.UID_PATTERN), "$NUM:1")
        preset = sublender_library.generate_preset("Mine", self.material.name)
        json.dumps(preset)
        identifiers = {v["identifier"] for v in preset["values"]}
        self.assertEqual(identifiers, {"roughness", "tint", "pattern"})

        other = helpers.new_material("Other", self.graph)
        other.sublender.library_uid = "wood_uid"
        globalvar.library["materials"]["wood_uid"] = {"presets": {"Mine": preset}}
        try:
            utils.apply_preset(other, "Mine")
        finally:
            del globalvar.library["materials"]["wood_uid"]
        other_settings = getattr(other, self.clss_name)
        self.assertAlmostEqual(getattr(other_settings, prop(samples.UID_ROUGHNESS)), 0.6, places=5)
        self.assertEqual(getattr(other_settings, prop(samples.UID_PATTERN)), "$NUM:1")
        for a, b in zip(getattr(other_settings, prop(samples.UID_TINT)), (0.2, 0.3, 0.4)):
            self.assertAlmostEqual(a, b, places=5)

    def test_eval_delegate(self):
        delegate = sbsar_import.EvalDelegate(self.material.name, self.clss_name)
        self.assertAlmostEqual(delegate["roughness"], 0.25)
        self.assertAlmostEqual(delegate["tint"].x, 0.5)
        self.assertEqual(delegate["pattern"], 2)
        self.assertEqual(delegate["$outputsize"].x, int(getattr(self.settings, consts.output_size_x)))
        self.assertFalse(delegate["unknown"])
        inputs = {i.identifier: i for i in self.graph.inputs}
        self.assertTrue(parser.eval_visible_if(inputs["glossy"].visibleIf, delegate))
        setattr(self.settings, prop(samples.UID_ROUGHNESS), 0.0)
        self.assertFalse(parser.eval_visible_if(inputs["glossy"].visibleIf, delegate))
        self.assertTrue(parser.eval_visible_if(inputs["pattern"].visibleIf, delegate))


class SceneSettingsTest(unittest.TestCase):
    def setUp(self):
        self.graph, self.clss_name, _ = helpers.register_wood()
        self.material = helpers.new_material("Wood", self.graph)
        self.other = helpers.new_material("Wood.001", self.graph)

    def tearDown(self):
        helpers.cleanup()

    def test_active_graph_and_instance(self):
        settings = bpy.context.scene.sublender_settings
        settings.active_graph = self.graph.pkgUrl
        self.assertEqual(settings.active_graph, self.graph.pkgUrl)
        settings.active_instance = "Wood.001"
        self.assertEqual(settings.active_instance, "Wood.001")
        settings.active_instance = "Wood"
        self.assertEqual(settings.active_instance, "Wood")


class WorkflowTest(unittest.TestCase):
    def tearDown(self):
        helpers.cleanup()

    def test_templates_inflate(self):
        self.assertTrue(globalvar.material_templates)
        for name, template in globalvar.material_templates.items():
            with self.subTest(template=name):
                material = bpy.data.materials.new(name)
                material.use_nodes = True
                workflow.inflate_template(material, name, True)
                nodes = material.node_tree.nodes
                for node_info in template["nodes"]:
                    node = nodes.get(node_info["name"])
                    self.assertIsNotNone(node, node_info["name"])
                    self.assertEqual(node.bl_idname, node_info["type"])
                self.assertEqual(len(material.node_tree.links), len(template["links"]))
                for texture in template["texture"]:
                    self.assertIsNotNone(nodes[texture].image)
                if "displacement" in template.get("options", []):
                    method = getattr(material, "displacement_method", None)
                    if method is None:
                        method = material.cycles.displacement_method
                    self.assertEqual(method, "DISPLACEMENT")


class LibraryTest(unittest.TestCase):
    def test_preview_command_line(self):
        target = tempfile.mkdtemp()
        default = sublender_library.generate_cmd_list(None, target, "/x/wood.sbsar", samples.GRAPH_URL)
        self.assertEqual(default[:5], ["render", "--input", "/x/wood.sbsar", "--input-graph", samples.GRAPH_URL])
        self.assertIn("$outputsize@9,9", default)
        self.assertEqual(default[default.index("--output-path") + 1], target)

        graph = helpers.wood_graph()
        preset = sublender_library.preset_inputs_to_dicts(graph.presets["Rough"].inputs)
        with_preset = sublender_library.generate_cmd_list(None, target, "/x/wood.sbsar", samples.GRAPH_URL, preset)
        # Presets are rendered at the preview size as well
        self.assertEqual(with_preset.count("$outputsize@9,9"), 1)
        self.assertIn("roughness@0.9", with_preset)
        self.assertIn("tiling@4,4", with_preset)

    def test_safe_name(self):
        self.assertEqual(sublender_library.safe_name("Preset", ["Preset.001", "Preset"]), "Preset.002")

    def test_safe_folder_name(self):
        self.assertEqual(sublender_library.safe_folder_name('Wood: "Oak"/v2?'), "Wood_ _Oak__v2_")
        self.assertEqual(sublender_library.safe_folder_name(".."), "graph")
        self.assertEqual(sublender_library.safe_folder_name("Bricks 001"), "Bricks 001")

    def test_flat_image_for_missing_maps(self):
        path = os.path.join(tempfile.mkdtemp(), "metallic.png")
        images = len(bpy.data.images)
        sublender_library.write_flat_image(path, (0.5, 0.5, 1.0, 1.0))
        self.assertEqual(len(bpy.data.images), images)
        image = bpy.data.images.load(path)
        try:
            self.assertEqual(tuple(image.size), (4, 4))
            self.assertAlmostEqual(image.pixels[0], 0.5, delta=0.01)
            self.assertAlmostEqual(image.pixels[2], 1.0, delta=0.01)
        finally:
            bpy.data.images.remove(image)


class EngineTest(unittest.TestCase):
    def test_eevee_engine_id(self):
        engine = sublender_library.eevee_engine_id()
        scene = bpy.context.scene
        previous = scene.render.engine
        scene.render.engine = engine
        self.assertEqual(scene.render.engine, engine)
        scene.render.engine = previous


class AsyncAndParsingTest(unittest.TestCase):
    def tearDown(self):
        helpers.cleanup()

    def test_parse_sbsar_in_blender_python(self):
        path = samples.make_sbsar(samples.TWO_GRAPHS_XML, tempfile.mkdtemp())
        loop = async_loop.get_loop()
        package = loop.run_until_complete(sbsar_import.load_sbsar_to_dict_async(path))
        self.assertEqual([g.pkgUrl for g in package.graphs], [samples.GRAPH_URL])
        self.assertIs(globalvar.sbsar_dict[path], package)

    def test_broken_package_does_not_raise(self):
        path = samples.make_sbsar("<broken", tempfile.mkdtemp(), name="broken.sbsar")
        loop = async_loop.get_loop()
        reports = []
        package = loop.run_until_complete(
            sbsar_import.load_sbsar_to_dict_async(path, lambda level, msg: reports.append((level, msg)))
        )
        self.assertIsNone(package)
        self.assertTrue(any("ERROR" in level for level, _ in reports))

    def test_timer_drives_the_loop_until_tasks_are_done(self):
        import asyncio

        loop = async_loop.get_loop()

        async def work():
            for _ in range(3):
                await asyncio.sleep(0)
            return "done"

        task = loop.create_task(work())
        async_loop.ensure_async_loop()
        try:
            self.assertTrue(bpy.app.timers.is_registered(async_loop._timer_kick))
            # Background mode runs no timers, call the callback like Blender would
            for _ in range(20):
                if async_loop._timer_kick() is None:
                    break
            else:
                self.fail("the timer never stopped")
            self.assertTrue(task.done())
            self.assertEqual(task.result(), "done")
        finally:
            async_loop.erase_async_loop()
        self.assertFalse(bpy.app.timers.is_registered(async_loop._timer_kick))


class CancelTest(unittest.TestCase):
    @unittest.skipUnless(os.path.exists("/bin/sleep"), "needs /bin/sleep")
    def test_cancel_kills_the_render_process(self):
        import asyncio
        import time

        from sublender.render import texture_render_base

        loop = async_loop.get_loop()
        task = loop.create_task(texture_render_base.run_sbsrender("/bin/sleep", ["30"]))
        # Let the process start
        loop.run_until_complete(asyncio.sleep(0.2))
        start = time.monotonic()
        async_loop.cancel_all_tasks()
        self.assertLess(time.monotonic() - start, 2.0)
        self.assertTrue(task.cancelled())
        self.assertEqual([t for t in asyncio.all_tasks(loop=loop) if not t.done()], [])


class LiveUpdateTest(unittest.TestCase):
    """Parameter changes must not start the modal operator in the context of the change:
    inside the color picker popup it is dropped together with the popup."""

    def setUp(self):
        self.graph, self.clss_name, _ = helpers.register_wood()
        self.material = helpers.new_material("Live", self.graph)
        self.settings = getattr(self.material, self.clss_name)
        self.calls = []
        self.original = async_loop.call_operator_later
        async_loop.call_operator_later = lambda context, op, **kwargs: self.calls.append((op, kwargs))
        bpy.context.scene.sublender_settings.live_update = True

    def tearDown(self):
        async_loop.call_operator_later = self.original
        bpy.context.scene.sublender_settings.live_update = False
        helpers.cleanup()

    def test_color_change_requests_a_render(self):
        setattr(self.settings, prop(samples.UID_TINT), (0.1, 0.9, 0.1))
        # The changed material, not the active one
        self.assertEqual(
            self.calls,
            [("sublender.render_texture_async", {"target_material": "Live", "input_id": samples.UID_TINT})],
        )

    def test_no_render_without_live_update(self):
        bpy.context.scene.sublender_settings.live_update = False
        setattr(self.settings, prop(samples.UID_TINT), (0.1, 0.9, 0.1))
        self.assertEqual(self.calls, [])


class ImportGraphTest(unittest.TestCase):
    """Runs SublenderOTImportGraph.import_one_graph without the dialog and the sbsrender step."""

    class FakeOperator:
        pass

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
        setattr(FakeOperator, _name, SublenderOTImportGraph.__dict__[_name])
    del _name

    def setUp(self):
        self.path = samples.make_sbsar(samples.SINGLE_GRAPH_XML, tempfile.mkdtemp())
        loop = async_loop.get_loop()
        loop.run_until_complete(sbsar_import.load_sbsar_to_dict_async(self.path))
        settings = bpy.context.scene.sublender_settings
        settings.importing_graphs.clear()
        self.item = settings.importing_graphs.add()
        self.item.graph_url = samples.GRAPH_URL
        self.item.material_name = "Imported"
        self.item.package_path = self.path
        self.item.material_template = "pbr_metallic_roughness_height.json"
        self.item.assign_to_selection = True
        self.operator = self.FakeOperator()
        self.operator.use_same_config = False
        self.operator.material_template = "pbr_metallic_roughness.json"
        self.operator.reports = []
        self.operator.report = lambda level, msg: self.operator.reports.append((level, msg))

    def tearDown(self):
        bpy.context.scene.sublender_settings.importing_graphs.clear()
        helpers.cleanup()

    def test_import_uses_the_graph_template(self):
        # The active object of the factory scene may be a camera: must not fail
        camera = bpy.data.objects.new("CameraObj", bpy.data.cameras.new("Cam"))
        bpy.context.scene.collection.objects.link(camera)
        bpy.context.view_layer.objects.active = camera
        try:
            self.assertTrue(self.operator.import_one_graph(bpy.context, self.item))
        finally:
            bpy.data.objects.remove(camera)
        material = bpy.data.materials[self.item.material_name]
        self.assertEqual(material.sublender.material_template, "pbr_metallic_roughness_height.json")
        # Nodes of the per graph template, not of the operator wide one
        self.assertIsNotNone(material.node_tree.nodes.get("height"))
        settings = getattr(material, helpers.clss_name_of(helpers.wood_graph()))
        self.assertTrue(getattr(settings, consts.SBS_CONFIGURED))
        self.assertTrue(settings.sbo_basecolor)
        self.assertTrue(settings.sbo_normal)

    def test_missing_graph_is_reported(self):
        self.item.graph_url = "pkg://does_not_exist"
        self.assertFalse(self.operator.import_one_graph(bpy.context, self.item))
        self.assertTrue(self.operator.reports)
