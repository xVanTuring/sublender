import os
import types

import pytest
import xmltodict

from sublender import consts
from sublender.parser import sbsarlite
from sublender.render import command_line
from tests.fixtures import samples


class FakeGraphSetting:
    """Mimics a generated PropertyGroup: getattr for values, is_property_set for changed ones."""

    def __init__(self, defaults, changed):
        self._values = dict(defaults)
        self._values.update(changed)
        self._changed = set(changed)

    def __getattr__(self, name):
        try:
            return self.__dict__["_values"][name]
        except KeyError:
            raise AttributeError(name) from None

    def is_property_set(self, name):
        return name in self._changed


@pytest.fixture(scope="module")
def wood():
    return sbsarlite.parse_sbsar_raw(xmltodict.parse(samples.SINGLE_GRAPH_XML)).graphs[0]


def prop(uid):
    return "sbp_" + uid


def make_setting(changed, lock=True, size_x="10", size_y="9"):
    defaults = {
        consts.output_size_x: size_x,
        consts.output_size_y: size_y,
        consts.output_size_lock: lock,
        "$randomseed": 0,
        prop(samples.UID_ROUGHNESS): 0.25,
        prop(samples.UID_TINT): [0.5, 0.4, 0.3],
        prop(samples.UID_GLOSSY): True,
        prop(samples.UID_PATTERN): "$NUM:2",
        prop(samples.UID_SINGLE_COMBO): "$NUM:0",
        prop(samples.UID_MASK_IMAGE): "",
        prop(samples.UID_TILING): [2, 3],
        prop(samples.UID_NO_GUI): 1.5,
        prop(samples.UID_OFFSET): [0.1, 0.2],
    }
    return FakeGraphSetting(defaults, changed)


def collect(param_list, flag):
    return [param_list[i + 1] for i, p in enumerate(param_list) if p == flag]


def test_only_changed_inputs_are_passed(wood):
    setting = make_setting(
        {
            prop(samples.UID_ROUGHNESS): 0.123456,
            prop(samples.UID_TINT): [1.0, 0.5, 0.0],
            prop(samples.UID_GLOSSY): False,
            prop(samples.UID_PATTERN): "$NUM:3",
            prop(samples.UID_TILING): [4, 5],
            "$randomseed": 42,
        }
    )
    params = []
    command_line.handle_input_list(setting, wood.inputs, params)
    assert collect(params, "--set-value") == [
        "$outputsize@10,10",
        "$randomseed@42",
        "roughness@0.123456",
        "tint@1,0.5,0",
        "glossy@0",
        "pattern@3",
        "tiling@4,5",
    ]
    assert collect(params, "--set-entry") == []


def test_unlocked_output_size_uses_height(wood):
    setting = make_setting({}, lock=False, size_x="11", size_y="8")
    params = []
    command_line.handle_input_list(setting, wood.inputs, params)
    assert collect(params, "--set-value") == ["$outputsize@11,8"]


def test_image_input_is_absolute(fake_bpy, wood, tmp_path):
    fake_bpy.data.filepath = str(tmp_path / "scene.blend")
    setting = make_setting({prop(samples.UID_MASK_IMAGE): "//textures/mask.png"})
    params = []
    command_line.handle_input_list(setting, wood.inputs, params)
    assert collect(params, "--set-entry") == [
        "mask_image@" + os.path.join(str(tmp_path), "textures/mask.png")
    ]


def test_inputs_without_property_are_skipped(wood):
    # The font input has no property in Blender
    setting = make_setting({})
    font = next(i for i in wood.inputs if i.identifier == "label_font")
    params = []
    command_line.handle_input_normal(font, setting, params)
    assert params == []


@pytest.mark.parametrize(
    "value, expected",
    [
        (0.5, "0.5"),
        (1.0, "1"),
        (0.0000004, "0"),
        (-0.25, "-0.25"),
        (True, "1"),
        (3, "3"),
        ([0.5, 1.0], "0.5,1"),
        ((1, 2, 3), "1,2,3"),
        ("text", "text"),
    ],
)
def test_convert_to_command_value(value, expected):
    info = types.SimpleNamespace(widget=None, prop="x")
    assert command_line.convert_to_command_value(None, info, value) == expected


def test_render_engine_and_memory():
    params = []
    prefs = types.SimpleNamespace(engine_enum="$default$", custom_engine="")
    command_line.handle_render_engine(params, prefs)
    assert params == []
    prefs.engine_enum = "ogl3"
    command_line.handle_render_engine(params, prefs)
    assert params == ["--engine", "ogl3"]
    params = []
    prefs.engine_enum, prefs.custom_engine = consts.CUSTOM, "vulkan"
    command_line.handle_render_engine(params, prefs)
    assert params == ["--engine", "vulkan"]
    params = []
    command_line.handle_memory(2048, params)
    assert params == ["--memory-budget", "2048"]
