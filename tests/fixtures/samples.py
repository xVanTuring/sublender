"""Synthetic sbsar descriptions shared by the unit tests and the Blender tests.

Real packages can't be committed (licensing, size), these cover the structures the parser has
to deal with: single child elements (dict instead of list), empty lists, every widget, hidden graphs,
presets with one or several inputs, outputs without usage.
"""
import os
import tempfile

GRAPH_URL = "pkg://wood_planks"
HIDDEN_GRAPH_URL = "pkg://hidden_helper"
ASMUID = "a1b2c3d4"

UID_OUTPUTSIZE = "1000"
UID_RANDOMSEED = "1001"
UID_ROUGHNESS = "1002"
UID_TINT = "1003"
UID_GLOSSY = "1004"
UID_PATTERN = "1005"
UID_SINGLE_COMBO = "1006"
UID_MASK_IMAGE = "1007"
UID_FONT = "1008"
UID_TILING = "1009"
UID_NO_GUI = "1010"
UID_OFFSET = "1011"

OUT_BASECOLOR = "2001"
OUT_NORMAL = "2002"
OUT_ROUGHNESS = "2003"
OUT_MASK = "2004"

WOOD_GRAPH_XML = """
  <graph pkgurl="pkg://wood_planks" label="Wood Planks" category="Materials/Wood" description="Planks">
   <inputs count="12">
    <input identifier="$outputsize" uid="1000" type="8" default="9,9" alteroutputs="2001,2002,2003,2004">
     <inputgui widget="combobox" label="Output Size" group="Global"/>
    </input>
    <input identifier="$randomseed" uid="1001" type="4" default="0" alteroutputs="2001,2002,2003,2004">
     <inputgui widget="slider" label="Random Seed" group="Global">
      <guislider min="0" max="10000" step="1" clamp="off"/>
     </inputgui>
    </input>
    <input identifier="roughness" uid="1002" type="0" default="0.25" alteroutputs="2003">
     <inputgui widget="slider" label="Roughness" group="Surface">
      <guislider min="0" max="1" step="0.01" clamp="on"/>
     </inputgui>
    </input>
    <input identifier="tint" uid="1003" type="2" default="0.5,0.4,0.3" alteroutputs="2001">
     <inputgui widget="color" label="Tint" group="Surface/Color"/>
    </input>
    <input identifier="glossy" uid="1004" type="4" default="1" alteroutputs="2003">
     <inputgui widget="togglebutton" label="Glossy" group="Surface" visibleif="input[&quot;roughness&quot;] &gt; 0.1">
      <guibutton label0="Off" label1="On"/>
     </inputgui>
    </input>
    <input identifier="pattern" uid="1005" type="4" default="2" alteroutputs="2001,2002">
     <inputgui widget="combobox" label="Pattern" group="Shape" visibleif="!input[&quot;glossy&quot;] || input[&quot;roughness&quot;] != 0.5">
      <guicombobox>
       <guicomboboxitem value="1" text="Straight"/>
       <guicomboboxitem value="2" text="Herringbone"/>
       <guicomboboxitem value="3" text="Chevron"/>
      </guicombobox>
     </inputgui>
    </input>
    <input identifier="single_choice" uid="1006" type="4" default="0">
     <inputgui widget="combobox" label="Single Choice" group="Shape">
      <guicombobox>
       <guicomboboxitem value="0" text="Only"/>
      </guicombobox>
     </inputgui>
    </input>
    <input identifier="mask_image" uid="1007" type="5">
     <inputgui widget="image" label="Mask Image" group="Shape"/>
    </input>
    <input identifier="label_font" uid="1008" type="7">
     <inputgui widget="font" label="Font" group="Shape"/>
    </input>
    <input identifier="tiling" uid="1009" type="8" default="2,3" alteroutputs="2001,2002,2003">
     <inputgui widget="slider" label="Tiling" group="Shape">
      <guislider min="1,1" max="16,16" step="1" clamp="off"/>
     </inputgui>
    </input>
    <input identifier="no_gui" uid="1010" type="0" default="1.5"/>
    <input identifier="offset" uid="1011" type="1" default="0.1,0.2" alteroutputs="2001">
     <inputgui widget="slider" label="Offset" group="Shape">
      <guislider min="-1" max="1" step="0.05" clamp="off"/>
     </inputgui>
    </input>
   </inputs>
   <outputs count="4">
    <output identifier="basecolor" uid="2001" format="0">
     <outputgui label="Base Color">
      <channels count="1"><channel names="baseColor"/></channels>
     </outputgui>
    </output>
    <output identifier="normal" uid="2002">
     <outputgui label="Normal">
      <channels count="1"><channel names="normal"/></channels>
     </outputgui>
    </output>
    <output identifier="roughness" uid="2003">
     <outputgui label="Roughness">
      <channels count="2"><channel names="roughness"/><channel names="specularLevel"/></channels>
     </outputgui>
    </output>
    <output identifier="mask" uid="2004">
     <outputgui label="Mask"/>
    </output>
   </outputs>
   <sbspresets count="2">
    <sbspreset label="Dark">
     <presetinput identifier="tint" uid="1003" type="2" value="0.1,0.05,0.02"/>
    </sbspreset>
    <sbspreset label="Rough">
     <presetinput identifier="roughness" uid="1002" type="0" value="0.9"/>
     <presetinput identifier="pattern" uid="1005" type="4" value="3"/>
     <presetinput identifier="glossy" uid="1004" type="4" value="0"/>
     <presetinput identifier="tiling" uid="1009" type="8" value="4,4"/>
    </sbspreset>
   </sbspresets>
  </graph>"""

HIDDEN_GRAPH_XML = """
  <graph pkgurl="pkg://hidden_helper" label="Helper" hideInLibrary="on">
   <inputs count="0"/>
   <outputs count="1">
    <output identifier="out" uid="3001"><outputgui label="Out"/></output>
   </outputs>
  </graph>"""


def package_xml(graphs_xml, asmuid=ASMUID):
    graphs_xml = list(graphs_xml)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<sbsdescription version="1.1" asmuid="{asmuid}" content="graphs">\n'
        ' <graphs count="{count}">{graphs}\n </graphs>\n'
        "</sbsdescription>\n"
    ).format(asmuid=asmuid, count=len(graphs_xml), graphs="".join(graphs_xml))


# Two graphs, one of them hidden: "graph" is a list in xmltodict's output
TWO_GRAPHS_XML = package_xml([WOOD_GRAPH_XML, HIDDEN_GRAPH_XML])
# A single graph: "graph" is a dict in xmltodict's output
SINGLE_GRAPH_XML = package_xml([WOOD_GRAPH_XML])

MINIMAL_XML = package_xml(
    [
        """
  <graph pkgurl="pkg://minimal" label="Ünïcode Gräph">
   <inputs count="1">
    <input identifier="$randomseed" uid="9001" type="4" default="0"/>
   </inputs>
   <outputs count="1">
    <output identifier="out" uid="9002"><outputgui label="Out"><channels count="0"/></outputgui></output>
   </outputs>
  </graph>"""
    ],
    asmuid="minimal",
)


def make_sbsar(xml_text, directory=None, name="wood_planks.sbsar"):
    """Write a sbsar (7z archive with the description xml and a fake binary) and return its path."""
    import py7zr

    directory = directory or tempfile.mkdtemp(prefix="sublender_test_")
    base = os.path.splitext(name)[0]
    xml_file = os.path.join(directory, base + ".xml")
    asm_file = os.path.join(directory, base + ".sbsasm")
    with open(xml_file, "w", encoding="utf-8") as f:
        f.write(xml_text)
    with open(asm_file, "wb") as f:
        f.write(b"\x00fake substance assembly\x00")
    path = os.path.join(directory, name)
    with py7zr.SevenZipFile(path, "w") as archive:
        archive.write(asm_file, base + ".sbsasm")
        archive.write(xml_file, base + ".xml")
    os.remove(xml_file)
    os.remove(asm_file)
    return path
