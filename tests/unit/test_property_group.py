import pytest
import xmltodict

from sublender import property_group
from sublender.parser import sbsarlite
from sublender.render.texture_render_base import collect_alter_outputs
from tests.fixtures import samples


@pytest.fixture(scope="module")
def inputs():
    graph = sbsarlite.parse_sbsar_raw(xmltodict.parse(samples.SINGLE_GRAPH_XML)).graphs[0]
    return {i.identifier: i for i in graph.inputs}


def kwargs_of(input_info):
    function, kwargs = property_group.build_property_kwargs(input_info)
    return function.__name__ if function else None, kwargs


def test_clamped_slider_uses_hard_limits(inputs):
    name, kwargs = kwargs_of(inputs["roughness"])
    assert name == "FloatProperty"
    assert kwargs["min"] == 0 and kwargs["max"] == 1
    assert "soft_min" not in kwargs
    assert kwargs["default"] == pytest.approx(0.25)
    assert kwargs["name"] == "Roughness"


def test_unclamped_slider_uses_soft_limits(inputs):
    name, kwargs = kwargs_of(inputs["tiling"])
    assert name == "IntVectorProperty"
    assert kwargs["size"] == 2
    assert kwargs["soft_min"] == 1 and kwargs["soft_max"] == 16
    assert "min" not in kwargs
    assert kwargs["step"] == 1
    assert kwargs["default"] == [2, 3]


def test_color(inputs):
    name, kwargs = kwargs_of(inputs["tint"])
    assert name == "FloatVectorProperty"
    assert kwargs["subtype"] == "COLOR"
    assert kwargs["size"] == 3
    assert (kwargs["min"], kwargs["max"]) == (0.0, 1.0)


def test_toggle_is_bool(inputs):
    name, kwargs = kwargs_of(inputs["glossy"])
    assert name == "BoolProperty"
    assert kwargs["default"] is True
    assert "min" not in kwargs


def test_combobox_is_enum(inputs):
    name, kwargs = kwargs_of(inputs["pattern"])
    assert name == "EnumProperty"
    assert kwargs["default"] == "$NUM:2"
    assert len(kwargs["items"]) == 3


def test_combobox_invalid_default_is_dropped(inputs):
    import dataclasses

    broken = dataclasses.replace(inputs["pattern"], default="$NUM:99")
    _, kwargs = kwargs_of(broken)
    assert "default" not in kwargs


def test_image_and_font(inputs):
    name, kwargs = kwargs_of(inputs["mask_image"])
    assert name == "StringProperty"
    assert kwargs["subtype"] == "FILE_PATH"
    assert kwargs_of(inputs["label_font"]) == (None, None)
    assert property_group.build_input_property(inputs["label_font"]) is None


def test_vector_default_is_padded(inputs):
    import dataclasses

    short = dataclasses.replace(inputs["offset"], default=0.5)
    _, kwargs = kwargs_of(short)
    assert kwargs["default"] == [0.5, 0.5]


def test_build_input_property_has_update_callback(inputs):
    deferred = property_group.build_input_property(inputs["roughness"])
    assert callable(deferred.keywords["update"])


def test_graph_output_parse():
    graph = sbsarlite.parse_sbsar_raw(xmltodict.parse(samples.SINGLE_GRAPH_XML)).graphs[0]
    info = property_group.graph_output_parse(graph.outputs)
    assert [o.name for o in info.list] == ["basecolor", "normal", "roughness", "mask"]
    assert info.usage == {
        "baseColor": ["basecolor"],
        "normal": ["normal"],
        "roughness": ["roughness"],
        "specularLevel": ["roughness"],
    }


def test_collect_alter_outputs(inputs):
    all_inputs = list(inputs.values())
    assert collect_alter_outputs(all_inputs, {samples.UID_ROUGHNESS}) == {samples.OUT_ROUGHNESS}
    assert collect_alter_outputs(all_inputs, {samples.UID_ROUGHNESS, samples.UID_TINT}) == {
        samples.OUT_ROUGHNESS,
        samples.OUT_BASECOLOR,
    }
    # Unknown input, input without alteroutputs, or "" (unknown change): render everything
    assert collect_alter_outputs(all_inputs, {"nope"}) is None
    assert collect_alter_outputs(all_inputs, {samples.UID_SINGLE_COMBO}) is None
    assert collect_alter_outputs(all_inputs, {""}) is None
    assert collect_alter_outputs(all_inputs, set()) is None
