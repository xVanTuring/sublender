import os
import shutil
import tempfile
import typing
from collections import OrderedDict
from dataclasses import dataclass
from enum import Enum, IntEnum

from .. import parser


class SBSARTypeEnum(IntEnum):
    FLOAT1 = 0
    FLOAT2 = 1
    FLOAT3 = 2
    FLOAT4 = 3
    INTEGER1 = 4
    IMAGE = 5
    STRING = 6
    FONT = 7
    INTEGER2 = 8
    INTEGER3 = 9
    INTEGER4 = 10


SbsarValueType = float | list[float] | int | list[int] | str | None


class SBSARWidgetEnum(Enum):
    togglebutton = "togglebutton"
    slider = "slider"
    color = "color"
    combobox = "combobox"


@dataclass
class SbsarPresetInputData:
    identifier: str
    type: int | SBSARTypeEnum
    uid: str
    prop: str
    value: str


@dataclass
class SbsarGraphOutputData:
    identifier: str
    uid: str
    label: str
    usages: typing.List[str]


@dataclass
class SbsarGraphInputData:
    uid: str
    identifier: str
    type: int | SBSARTypeEnum
    prop: str
    widget: SBSARWidgetEnum | None = None
    default: SbsarValueType = None
    label: str | None = None
    visibleIf: str | None = None
    group: str | None = None
    min: float | None = None
    max: float | None = None
    step: float | None = None
    clamp: bool | None = None
    combo_items: typing.List[typing.Tuple[str, str, str]] | None = None
    label0: str | None = None
    label1: str | None = None
    alteroutputs: typing.List[str] | None = None


@dataclass
class SbsarGraphPresetData:
    preset_name: str
    inputs: typing.List[SbsarPresetInputData]


@dataclass
class SbsarGraphData:
    pkgUrl: str
    label: str
    inputs: typing.List[SbsarGraphInputData]
    outputs: typing.List[SbsarGraphOutputData]
    category: str
    description: str
    presets: typing.Dict[str, SbsarGraphPresetData]


@dataclass
class SbsarPackageData:
    graphs: typing.List[SbsarGraphData]
    asmuid: str


def _as_list(value) -> list:
    """xmltodict gives a dict for a single child element, a list for several and
    nothing at all for none. Normalize all three cases to a list."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _children(container, tag: str) -> list:
    if not container:
        return []
    return _as_list(container.get(tag))


def _widget_is(widget, expected: SBSARWidgetEnum) -> bool:
    if isinstance(widget, SBSARWidgetEnum):
        return widget is expected
    return widget == expected.value


def parse_sbsar_raw(raw: OrderedDict) -> SbsarPackageData:
    description = raw["sbsdescription"]
    parsed_sbsar: SbsarPackageData = SbsarPackageData(graphs=[], asmuid=description.get("@asmuid", ""))
    for graph in _children(description.get("graphs"), "graph"):
        if graph.get("@hideInLibrary") == "on":
            continue
        parsed_sbsar.graphs.append(parse_graph(graph))
    return parsed_sbsar


def parse_graph(raw: OrderedDict) -> SbsarGraphData:
    parsed_graph = SbsarGraphData(
        pkgUrl=raw["@pkgurl"],
        label=raw["@label"],
        inputs=[],
        outputs=[],
        category=raw.get("@category", ""),
        description=raw.get("@description", ""),
        presets={},
    )

    if parsed_graph.category is not None:
        parsed_graph.category = parsed_graph.category.split("/")[-1]

    for raw_input in _children(raw.get("inputs"), "input"):
        parsed_graph.inputs.append(parse_input(raw_input))

    for raw_output in _children(raw.get("outputs"), "output"):
        parsed_graph.outputs.append(parse_output(raw_output))

    for raw_preset in _children(raw.get("sbspresets"), "sbspreset"):
        preset_name, preset = parse_preset(raw_preset)
        parsed_graph.presets[preset_name] = preset
    return parsed_graph


def parse_preset(raw: OrderedDict) -> typing.Tuple[str, SbsarGraphPresetData]:
    preset_name = raw.get("@label") or "No Preset Name"
    preset = SbsarGraphPresetData(
        preset_name=preset_name,
        inputs=[],
    )
    for p_input in _as_list(raw.get("presetinput")):
        input_info = SbsarPresetInputData(
            identifier=p_input.get("@identifier"),
            type=int(p_input.get("@type")),
            uid=p_input.get("@uid"),
            prop=parser.uid_prop(p_input.get("@uid")),
            value=p_input.get("@value"),
        )
        preset.inputs.append(input_info)
    return preset_name, preset


def parse_output(raw: OrderedDict) -> SbsarGraphOutputData:
    output_gui = raw.get("outputgui") or {}
    parsed_output = SbsarGraphOutputData(
        identifier=raw["@identifier"],
        uid=raw["@uid"],
        label=output_gui.get("@label") or raw["@identifier"],
        usages=[],
    )
    for channel in _children(output_gui.get("channels"), "channel"):
        if channel.get("@names"):
            parsed_output.usages.append(channel["@names"])

    return parsed_output


def parse_input(raw: OrderedDict) -> SbsarGraphInputData:
    parsed_input = SbsarGraphInputData(
        uid=raw["@uid"],
        identifier=raw["@identifier"],
        type=int(raw["@type"]),
        prop=parser.uid_prop(raw["@uid"]),
    )
    if parsed_input.identifier == "$randomseed":
        parsed_input.prop = "$randomseed"
    if raw.get("@default") is not None:
        default_value = parse_str_value(raw["@default"], parsed_input.type)
        parsed_input.default = default_value
    else:
        parsed_input.default = None

    if raw.get("inputgui") is not None:
        parse_gui(raw["inputgui"], parsed_input.type, parsed_input)
    else:
        # prevent any error
        parsed_input.widget = None
        parsed_input.label = None
        parsed_input.visibleIf = None
        parsed_input.group = None
        parsed_input.min = None
        parsed_input.max = None
        parsed_input.step = None
        parsed_input.clamp = None
        parsed_input.label0 = None
        parsed_input.label1 = None
        parsed_input.combo_items = None

    if raw.get("@alteroutputs") is not None:
        alteroutputs = raw.get("@alteroutputs").split(",")
        parsed_input.alteroutputs = alteroutputs
    return parsed_input


def parse_gui(raw: OrderedDict, type_num: int, parsed_input: SbsarGraphInputData):
    parsed_input.widget = raw.get("@widget")
    parsed_input.label = raw.get("@label")
    parsed_input.visibleIf = raw.get("@visibleif")
    parsed_input.group = raw.get("@group")

    if _widget_is(parsed_input.widget, SBSARWidgetEnum.slider):
        guislider: typing.Optional[typing.Dict] = raw.get("guislider")
        if guislider is not None:
            if guislider.get("@min"):
                parsed_input.min = parse_str_value(guislider["@min"], type_num)
                if isinstance(parsed_input.min, list):
                    parsed_input.min = parsed_input.min[0]

            if guislider.get("@max"):
                parsed_input.max = parse_str_value(guislider["@max"], type_num)
                if isinstance(parsed_input.max, list):
                    parsed_input.max = parsed_input.max[0]

            if guislider.get("@step"):
                parsed_input.step = parse_str_value(guislider["@step"], type_num)
                if isinstance(parsed_input.step, list):
                    parsed_input.step = parsed_input.step[0]
                if type_num < SBSARTypeEnum.INTEGER1:
                    if parsed_input.step:
                        parsed_input.step = parsed_input.step * 100

            if guislider.get("@clamp") == "on":
                parsed_input.clamp = True
            else:
                parsed_input.clamp = False
            # parsed_input['label0'] = raw.get('guislider').get('@label0')
            # parsed_input['label1'] = raw.get('guislider').get('@label1')
            # parsed_input['label2'] = raw.get('guislider').get('@label2')
            # parsed_input['label3'] = raw.get('guislider').get('@label3')
    elif _widget_is(parsed_input.widget, SBSARWidgetEnum.togglebutton):
        guibutton: typing.Optional[typing.Dict] = raw.get("guibutton")
        if guibutton is not None:
            parsed_input.label0 = guibutton.get("@label0")
            parsed_input.label1 = guibutton.get("@label1")
    elif _widget_is(parsed_input.widget, SBSARWidgetEnum.combobox):
        combo_items = [
            (
                "$NUM:{0}".format(raw_combobox_item.get("@value")),
                raw_combobox_item.get("@text") or "",
                raw_combobox_item.get("@text") or "",
            )
            for raw_combobox_item in _children(raw.get("guicombobox"), "guicomboboxitem")
        ]
        if combo_items:
            parsed_input.combo_items = combo_items
            if parsed_input.default is not None:
                parsed_input.default = "$NUM:{0}".format(parsed_input.default)


def parse_str_value(raw_str: str, type_num: int) -> SbsarValueType:
    if type_num < SBSARTypeEnum.INTEGER1:
        convert = float
    elif type_num == SBSARTypeEnum.INTEGER1 or type_num > SBSARTypeEnum.FONT:
        convert = int
    else:
        return raw_str
    parts = [value.strip() for value in str(raw_str).split(",") if value.strip() != ""]
    if not parts:
        return None
    if convert is int:
        # Some packages store integers as "1.0"
        parsed = [int(float(value)) for value in parts]
    else:
        parsed = [float(value) for value in parts]
    if len(parsed) == 1:
        return parsed[0]
    return parsed


def parse_xml_string(raw_xml_str: str) -> SbsarPackageData:
    import xml.parsers.expat

    import xmltodict

    try:
        raw_sbs_xml = xmltodict.parse(raw_xml_str)
    except xml.parsers.expat.ExpatError as e:
        raise ValueError("Failed to parse sbsar description xml: {}".format(e)) from None
    return parse_sbsar_raw(raw_sbs_xml)


def parse_doc(file_path: str) -> SbsarPackageData | None:
    import py7zr

    with py7zr.SevenZipFile(file_path, mode="r") as archive:
        xml_names = [name for name in archive.getnames() if name.lower().endswith(".xml")]
        if not xml_names:
            return None
        # Only the package description is needed, it is the first xml in the archive.
        xml_name = xml_names[0]
        unzip_dir = tempfile.mkdtemp(prefix="sublender_")
        try:
            archive.extract(unzip_dir, targets=[xml_name])
            # The xml is always UTF-8, never rely on the platform default encoding (cp1252 on Windows).
            with open(os.path.join(unzip_dir, xml_name), "r", encoding="utf-8") as f:
                raw_xml_str = f.read()
        finally:
            shutil.rmtree(unzip_dir, ignore_errors=True)
    if raw_xml_str.strip() == "":
        raise ValueError("Description xml of {} is empty".format(file_path))
    return parse_xml_string(raw_xml_str)
