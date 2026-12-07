import types

import pytest

from sublender import formatting
from sublender.datatypes import OutputInfoData


@pytest.mark.parametrize(
    "name, existing, expected",
    [
        ("Wood", set(), "Wood"),
        ("Wood", {"Wood"}, "Wood.001"),
        ("Wood", {"Wood", "Wood.001", "Wood.002"}, "Wood.003"),
        ("Wood.001", {"Wood.001", "Wood.002"}, "Wood.003"),
        ("Metal.Rusty", {"Metal.Rusty"}, "Metal.Rusty.001"),
        ("Preset", {"Preset.001", "Preset"}, "Preset.002"),
    ],
)
def test_unique_name(name, existing, expected):
    assert formatting.unique_name(name, existing) == expected


def test_new_material_name_uses_scene_materials(fake_bpy):
    fake_bpy.data.materials.extend(
        [types.SimpleNamespace(name="Wood"), types.SimpleNamespace(name="Wood.001")]
    )
    assert formatting.new_material_name("Wood") == "Wood.002"
    assert formatting.new_material_name("") == "Material"


def test_names_are_stable():
    # These names are the keys of the values stored in .blend files, they must never change
    assert formatting.gen_clss_name("pkg://wood_planks") == "sb_wood_planks"
    assert formatting.sb_output_to_prop("basecolor") == "sbo_basecolor"
    assert formatting.sb_output_format_to_prop("basecolor") == "sbo_format_basecolor"
    assert formatting.sb_output_dep_to_prop("basecolor") == "sbo_dep_basecolor"


def test_gen_image_name():
    with_usage = OutputInfoData(name="basecolor", usages=["baseColor"], label="Base Color", uid="1")
    without_usage = OutputInfoData(name="mask", usages=[], label="Mask", uid="2")
    assert formatting.gen_image_name("Wood", with_usage) == "Wood_baseColor"
    assert formatting.gen_image_name("Wood", without_usage) == "Wood_mask"
