import os

import pytest
import xmltodict

from sublender.parser import sbsarlite
from sublender.parser.sbsarlite import SBSARTypeEnum
from tests.fixtures import samples


def parse(xml_text):
    return sbsarlite.parse_sbsar_raw(xmltodict.parse(xml_text))


@pytest.fixture(scope="module")
def wood():
    package = parse(samples.TWO_GRAPHS_XML)
    return package.graphs[0]


def inputs_by_id(graph):
    return {i.identifier: i for i in graph.inputs}


def test_hidden_graph_is_skipped():
    package = parse(samples.TWO_GRAPHS_XML)
    assert package.asmuid == samples.ASMUID
    assert [g.pkgUrl for g in package.graphs] == [samples.GRAPH_URL]


def test_single_graph_is_parsed():
    # A single <graph> becomes a dict instead of a list in xmltodict's output
    package = parse(samples.SINGLE_GRAPH_XML)
    assert [g.pkgUrl for g in package.graphs] == [samples.GRAPH_URL]


def test_graph_attributes(wood):
    assert wood.label == "Wood Planks"
    assert wood.category == "Wood"
    assert wood.description == "Planks"
    assert len(wood.inputs) == 12
    assert len(wood.outputs) == 4


def test_slider_range_and_step(wood):
    roughness = inputs_by_id(wood)["roughness"]
    assert roughness.type == SBSARTypeEnum.FLOAT1
    assert roughness.widget == "slider"
    assert roughness.default == pytest.approx(0.25)
    assert roughness.min == 0
    assert roughness.max == 1
    # Blender's float step is in 1/100 units
    assert roughness.step == pytest.approx(1.0)
    assert roughness.clamp is True
    assert roughness.group == "Surface"
    assert roughness.alteroutputs == [samples.OUT_ROUGHNESS]


def test_vector_slider_takes_first_component(wood):
    tiling = inputs_by_id(wood)["tiling"]
    assert tiling.type == SBSARTypeEnum.INTEGER2
    assert tiling.default == [2, 3]
    assert tiling.min == 1
    assert tiling.max == 16
    assert tiling.step == 1
    assert tiling.clamp is False


def test_togglebutton(wood):
    glossy = inputs_by_id(wood)["glossy"]
    assert glossy.widget == "togglebutton"
    assert glossy.label0 == "Off"
    assert glossy.label1 == "On"
    assert glossy.visibleIf == 'input["roughness"] > 0.1'


def test_combobox_items_and_default(wood):
    pattern = inputs_by_id(wood)["pattern"]
    assert pattern.combo_items == [
        ("$NUM:1", "Straight", "Straight"),
        ("$NUM:2", "Herringbone", "Herringbone"),
        ("$NUM:3", "Chevron", "Chevron"),
    ]
    assert pattern.default == "$NUM:2"


def test_combobox_with_single_item(wood):
    single = inputs_by_id(wood)["single_choice"]
    assert single.combo_items == [("$NUM:0", "Only", "Only")]
    assert single.default == "$NUM:0"


def test_combobox_without_items_keeps_integer_default(wood):
    # $outputsize says combobox but has no items
    output_size = inputs_by_id(wood)["$outputsize"]
    assert output_size.combo_items is None
    assert output_size.default == [9, 9]


def test_color_and_randomseed(wood):
    by_id = inputs_by_id(wood)
    assert by_id["tint"].widget == "color"
    assert by_id["tint"].default == pytest.approx([0.5, 0.4, 0.3])
    assert by_id["$randomseed"].prop == "$randomseed"
    assert by_id["roughness"].prop == "sbp_" + samples.UID_ROUGHNESS


def test_input_without_gui(wood):
    no_gui = inputs_by_id(wood)["no_gui"]
    assert no_gui.widget is None
    assert no_gui.label is None
    assert no_gui.default == pytest.approx(1.5)


def test_image_and_font_have_no_default(wood):
    by_id = inputs_by_id(wood)
    assert by_id["mask_image"].type == SBSARTypeEnum.IMAGE
    assert by_id["mask_image"].default is None
    assert by_id["label_font"].type == SBSARTypeEnum.FONT


def test_outputs_and_usages(wood):
    outputs = {o.identifier: o for o in wood.outputs}
    assert outputs["basecolor"].usages == ["baseColor"]
    assert outputs["basecolor"].label == "Base Color"
    assert outputs["roughness"].usages == ["roughness", "specularLevel"]
    # No <channels> at all
    assert outputs["mask"].usages == []


def test_presets(wood):
    assert list(wood.presets) == ["Dark", "Rough"]
    dark = wood.presets["Dark"]
    assert dark.preset_name == "Dark"
    assert [(i.identifier, i.value, i.prop) for i in dark.inputs] == [
        ("tint", "0.1,0.05,0.02", "sbp_" + samples.UID_TINT)
    ]
    assert len(wood.presets["Rough"].inputs) == 4


def test_empty_inputs_and_channels():
    package = parse(samples.MINIMAL_XML)
    graph = package.graphs[0]
    assert graph.label == "Ünïcode Gräph"
    assert graph.outputs[0].usages == []
    hidden_only = parse(samples.package_xml([samples.HIDDEN_GRAPH_XML.replace(' hideInLibrary="on"', "")]))
    assert hidden_only.graphs[0].inputs == []


@pytest.mark.parametrize(
    "raw, type_num, expected",
    [
        ("0.5", SBSARTypeEnum.FLOAT1, 0.5),
        ("0.5,1", SBSARTypeEnum.FLOAT2, [0.5, 1.0]),
        ("3", SBSARTypeEnum.INTEGER1, 3),
        ("1.0", SBSARTypeEnum.INTEGER1, 1),
        ("2, 3", SBSARTypeEnum.INTEGER2, [2, 3]),
        ("", SBSARTypeEnum.FLOAT1, None),
        ("path/to/image.png", SBSARTypeEnum.IMAGE, "path/to/image.png"),
        ("text", SBSARTypeEnum.STRING, "text"),
    ],
)
def test_parse_str_value(raw, type_num, expected):
    assert sbsarlite.parse_str_value(raw, type_num) == expected


def test_parse_doc_reads_7z_archive(tmp_path):
    path = samples.make_sbsar(samples.TWO_GRAPHS_XML, str(tmp_path))
    package = sbsarlite.parse_doc(path)
    assert [g.pkgUrl for g in package.graphs] == [samples.GRAPH_URL]
    # Temporary extraction folder is cleaned up, the archive is closed (can be removed on Windows)
    os.remove(path)


def test_parse_doc_handles_utf8(tmp_path):
    path = samples.make_sbsar(samples.MINIMAL_XML, str(tmp_path), name="minimal.sbsar")
    assert sbsarlite.parse_doc(path).graphs[0].label == "Ünïcode Gräph"


def test_parse_doc_rejects_broken_xml(tmp_path):
    path = samples.make_sbsar("<sbsdescription><graphs>", str(tmp_path), name="broken.sbsar")
    with pytest.raises(ValueError):
        sbsarlite.parse_doc(path)


def test_parse_doc_without_xml_returns_none(tmp_path):
    import py7zr

    path = str(tmp_path / "empty.sbsar")
    data = tmp_path / "data.bin"
    data.write_bytes(b"123")
    with py7zr.SevenZipFile(path, "w") as archive:
        archive.write(str(data), "data.bin")
    assert sbsarlite.parse_doc(path) is None
