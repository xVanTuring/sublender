"""Substance Remote Engine: value conversion and the session, against a fake engine."""
import asyncio
import os
import time

import pytest

from sublender.parser import sbsarlite
from sublender.render import sre_engine, sre_protocol as proto
from sublender.render.sre_engine import OutputRequest
from sublender.render.sre_protocol import SreError
from tests.fixtures import fake_sre, samples

OP_LOAD, OP_UPDATE, OP_RENDER, OP_REMOVE, OP_ADD_CLIENT = 20, 24, 25, 21, 10
OUTPUTS = ["basecolor", "normal", "roughness", "mask"]


# -- values -------------------------------------------------------------------------------------

@pytest.mark.parametrize("engine_type,value,expected", [
    ("float", 0.25, 0.25),
    ("float", "0.5", 0.5),
    ("float3", (0.1, 0.2, 0.3), [0.1, 0.2, 0.3]),
    ("float3", "0.1,0.2,0.3", [0.1, 0.2, 0.3]),
    ("float4", [0.5], [0.5, 0.5, 0.5, 0.5]),
    ("float2", [1, 2, 3], [1.0, 2.0]),
    ("integer", True, 1),
    ("integer", False, 0),
    ("integer", "$NUM:3", 3),
    ("integer", 2.6, 3),
    ("integer2", [9, 7], [9, 7]),
    ("integer2", "9,9", [9, 9]),
    ("image", "", "NONE"),
    ("image", "/x/mask.png", "/x/mask.png"),
    ("string", "abc", "abc"),
])
def test_to_engine_value(engine_type, value, expected):
    assert proto.to_engine_value(engine_type, value) == expected


def test_to_engine_value_rejects_empty_numbers():
    with pytest.raises(ValueError):
        proto.to_engine_value("float", "")


def test_values_equal():
    assert proto.values_equal(0.1 + 0.2, 0.3)
    assert proto.values_equal([1, 2], [1.0, 2.0])
    assert not proto.values_equal([1, 2], [1, 3])
    assert not proto.values_equal(1, [1, 1])
    assert proto.values_equal("", "NONE")
    assert proto.values_equal(None, "")
    assert not proto.values_equal("a.png", "NONE")
    # No value reported by the engine: always sent
    assert not proto.values_equal(None, 0.5)
    assert not proto.values_equal([0.1], None)


def test_changed_inputs():
    inputs = {
        "tint": {"id": 1, "identifier": "tint", "type": "float3", "value": [1.0, 1.0, 1.0]},
        "rough": {"id": 2, "identifier": "rough", "type": "float", "value": 0.5},
        "pattern": {"id": 3, "identifier": "pattern", "type": "integer", "value": 0},
    }
    changes = proto.changed_inputs(inputs, {
        "tint": (1.0, 1.0, 1.0), "rough": 0.7, "pattern": "$NUM:2", "unknown": 3, "rough_bad": "x",
    })
    assert [(i["identifier"], v) for i, v in changes] == [("rough", 0.7), ("pattern", 2)]


@pytest.mark.parametrize("engine_format,bit_depth,pixel_format,expected", [
    ("PNG", "0", 0, "8"),
    ("PNG", "0", 0x1C, "16"),
    ("PNG", "16", 0, "16"),
    ("PNG", "32f", 0, "16"),
    ("JPG", "16", 0, "8"),
    ("TIFF", "16f", 0, "32"),
    ("EXR", "0", 0, "32"),
    ("EXR", "8", 0, "32"),
])
def test_output_bit_depth(engine_format, bit_depth, pixel_format, expected):
    assert proto.output_bit_depth(engine_format, bit_depth, pixel_format) == expected


def test_output_format():
    assert proto.output_format("png") == "PNG"
    assert proto.output_format("jpg") == "JPG"
    assert proto.output_format("exr") == "EXR"


# -- session -------------------------------------------------------------------------------------

def describe(path):
    return fake_sre.describe_package(sbsarlite.parse_doc(path))


@pytest.fixture
def engine():
    fake = fake_sre.FakeSre(describe)
    yield fake
    fake.stop()


@pytest.fixture
def session(engine):
    s = sre_engine.Session(port=engine.port)
    yield s
    s.shutdown()


@pytest.fixture
def package(tmp_path):
    return samples.make_sbsar(samples.SINGLE_GRAPH_XML, str(tmp_path))


CONFIG = sre_engine.EngineConfig(toolkit_dir="/nonexistent/integration-tools")


def render(session, package, target, values=None, outputs=OUTPUTS, key="Material"):
    requests = [OutputRequest(o, o) for o in outputs]
    return asyncio.run(session.render(key, package, samples.GRAPH_URL, values or {"$outputsize": [4, 4]},
                                      requests, str(target), CONFIG, timeout=10))


def test_render_writes_the_requested_outputs(session, engine, package, tmp_path):
    files = render(session, package, tmp_path, outputs=["basecolor", "normal"])
    assert files == {"basecolor": str(tmp_path / "basecolor.png"), "normal": str(tmp_path / "normal.png")}
    assert fake_sre.png_size(files["basecolor"]) == (16, 16)
    assert not (tmp_path / "roughness.png").exists()
    assert not engine.crashed
    # Every output is listed, only the requested ones are enabled
    request = engine.operations(OP_RENDER)[-1]["data"]["render"]
    assert {o["identifier"]: o["enabled"] for o in request["outputs"]} == {
        "basecolor": True, "normal": True, "roughness": False, "mask": False}
    assert all(o["format"] == "PNG" for o in request["outputs"])
    assert len(engine.operations(OP_ADD_CLIENT)) == 1


def test_load_takes_output_size_and_normal_format(session, engine, package, tmp_path):
    render(session, package, tmp_path, values={"$outputsize": [5, 3]})
    load = engine.operations(OP_LOAD)[0]["data"]["substance"]
    assert load["$outputsize"] == [5, 3]
    assert load["normal_format"] == 1
    assert load["file"] == os.path.normpath(package)
    assert fake_sre.png_size(str(tmp_path / "basecolor.png")) == (32, 8)


def test_only_changed_values_are_sent(session, engine, package, tmp_path):
    render(session, package, tmp_path)
    first = (tmp_path / "basecolor.png").read_bytes()
    assert engine.operations(OP_UPDATE) == []

    render(session, package, tmp_path, values={"$outputsize": [4, 4], "roughness": 0.9})
    updates = engine.operations(OP_UPDATE)
    assert [u["data"]["input"]["identifier"] for u in updates] == ["roughness"]
    assert updates[0]["data"]["input"]["value"] == 0.9
    assert len(engine.operations(OP_LOAD)) == 1
    assert (tmp_path / "basecolor.png").read_bytes() != first

    render(session, package, tmp_path, values={"$outputsize": [4, 4], "roughness": 0.9})
    assert len(engine.operations(OP_UPDATE)) == 1


def test_one_instance_per_key(session, engine, package, tmp_path):
    render(session, package, tmp_path / "a", key="A")
    render(session, package, tmp_path / "b", key="B")
    render(session, package, tmp_path / "a", key="A")
    assert len(engine.operations(OP_LOAD)) == 2
    assert len(engine.substances) == 2


def test_another_package_replaces_the_instance(session, engine, package, tmp_path):
    render(session, package, tmp_path)
    (tmp_path / "other").mkdir()
    other = samples.make_sbsar(samples.SINGLE_GRAPH_XML, str(tmp_path / "other"))
    render(session, other, tmp_path)
    assert len(engine.operations(OP_LOAD)) == 2
    assert len(engine.operations(OP_REMOVE)) == 1
    assert len(engine.substances) == 1


def test_modified_package_is_loaded_again(session, engine, package, tmp_path):
    render(session, package, tmp_path)
    later = time.time() + 10
    os.utime(package, (later, later))
    render(session, package, tmp_path)
    assert len(engine.operations(OP_LOAD)) == 2


def test_forgotten_instances_are_removed(session, engine, package, tmp_path):
    render(session, package, tmp_path)
    session.forget_instances()
    render(session, package, tmp_path)
    assert len(engine.operations(OP_REMOVE)) == 1
    assert len(engine.substances) == 1


def test_restarted_engine_is_used_again(session, engine, package, tmp_path):
    render(session, package, tmp_path)
    port = engine.port
    engine.stop()
    restarted = fake_sre.FakeSre(describe, port=port)
    try:
        files = render(session, package, tmp_path)
        assert files["basecolor"] is not None
        # Connected and loaded again
        assert len(restarted.operations(OP_ADD_CLIENT)) == 1
        assert len(restarted.operations(OP_LOAD)) == 1
    finally:
        restarted.stop()


def test_missing_engine_is_reported(engine, package, tmp_path):
    engine.stop()
    session = sre_engine.Session(port=engine.port)
    try:
        with pytest.raises(SreError, match="Integration Tools not found"):
            render(session, package, tmp_path)
    finally:
        session.shutdown()


def test_missing_package_is_reported(session, tmp_path):
    with pytest.raises(SreError, match="not found"):
        render(session, str(tmp_path / "missing.sbsar"), tmp_path)


def test_unknown_graph_is_reported(session, package, tmp_path):
    with pytest.raises(SreError, match="pkg://nope"):
        asyncio.run(session.render("M", package, "pkg://nope", {}, [OutputRequest("basecolor", "basecolor")],
                                   str(tmp_path), CONFIG, timeout=10))


def test_failed_output_is_none(session, engine, package, tmp_path):
    engine.fail_outputs = {"normal"}
    files = render(session, package, tmp_path, outputs=["basecolor", "normal"])
    assert files["basecolor"] is not None
    assert files["normal"] is None


def test_render_timeout(session, engine, package, tmp_path):
    engine.render_delay = 3
    with pytest.raises(SreError, match="did not finish"):
        asyncio.run(session.render("M", package, samples.GRAPH_URL, {}, [OutputRequest("basecolor", "basecolor")],
                                   str(tmp_path), CONFIG, timeout=1))


def test_shutdown_disconnects(engine, package, tmp_path):
    session = sre_engine.Session(port=engine.port)
    render(session, package, tmp_path)
    assert engine.clients
    session.shutdown()
    assert engine.clients == {}
    assert session.callbacks is None


def test_late_result_of_an_abandoned_render_is_ignored(session, engine, package, tmp_path):
    render(session, package, tmp_path)
    # The first render times out, its result arrives while the second one waits for its own
    engine.render_delays = [1.5, 3.0]
    with pytest.raises(SreError, match="did not finish"):
        asyncio.run(session.render("Material", package, samples.GRAPH_URL, {"$outputsize": [4, 4], "roughness": 0.1},
                                   [OutputRequest("basecolor", "basecolor")], str(tmp_path), CONFIG, timeout=1))
    started = time.monotonic()
    files = asyncio.run(session.render("Material", package, samples.GRAPH_URL, {"$outputsize": [4, 4], "roughness": 0.9},
                                       [OutputRequest("basecolor", "basecolor")], str(tmp_path), CONFIG, timeout=10))
    assert time.monotonic() - started >= 2.5, "completed by the result of the first render"
    assert files["basecolor"] is not None
    # The late result may leave a folder behind, the next render removes it
    render(session, package, tmp_path)
    assert os.listdir(str(tmp_path / ".sre")) == []


class DeadProcess:
    returncode = 1

    def poll(self):
        return 1


class RunningProcess:
    def __init__(self):
        self.terminated = False

    def poll(self):
        return None

    def terminate(self):
        self.terminated = True

    def wait(self, timeout=None):
        return 0


def test_exited_own_engine_is_forgotten(session, engine, package, tmp_path):
    render(session, package, tmp_path)
    # The engine started here exited, another one runs on the port now
    session.process = DeadProcess()
    files = render(session, package, tmp_path)
    assert files["basecolor"] is not None
    assert session.process is None


def test_shutdown_leaves_an_engine_used_by_others(engine, package, tmp_path):
    engine.clients[999999] = {"pid": 999999}
    session = sre_engine.Session(port=engine.port)
    render(session, package, tmp_path)
    process = session.process = RunningProcess()
    session.shutdown()
    assert not process.terminated
    assert os.getpid() not in engine.clients


def test_shutdown_stops_an_engine_nobody_else_uses(engine, package, tmp_path):
    session = sre_engine.Session(port=engine.port)
    render(session, package, tmp_path)
    process = session.process = RunningProcess()
    session.shutdown()
    assert process.terminated


def test_shutdown_without_disconnecting(engine, package, tmp_path):
    session = sre_engine.Session(port=engine.port)
    render(session, package, tmp_path)
    process = session.process = RunningProcess()
    session.shutdown(disconnect=False)
    assert os.getpid() in engine.clients
    assert not process.terminated


def test_prune_removes_instances_of_deleted_materials(session, engine, package, tmp_path):
    render(session, package, tmp_path / "a", key="A")
    render(session, package, tmp_path / "b", key="B")
    session.prune({"B"})
    render(session, package, tmp_path / "b", key="B")
    assert len(engine.operations(OP_REMOVE)) == 1
    assert len(engine.substances) == 1


def test_edited_image_is_sent_again(session, engine, package, tmp_path):
    # Not "mask.png": the output "mask" is rendered into the same folder
    image = str(tmp_path / "input_image.png")
    fake_sre.write_png(image, 2, 2, b"\x00\x00\x00\xff")
    values = {"$outputsize": [4, 4], "mask_image": image}
    render(session, package, tmp_path, values=values)
    render(session, package, tmp_path, values=values)
    assert [u["data"]["input"]["value"] for u in engine.operations(OP_UPDATE)] == [image]
    later = time.time() + 10
    os.utime(image, (later, later))
    render(session, package, tmp_path, values=values)
    assert [u["data"]["input"]["value"] for u in engine.operations(OP_UPDATE)] == [image, "NONE", image]


def test_file_errors_are_reported_as_engine_errors(session, package, tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("not a folder")
    with pytest.raises(SreError):
        render(session, package, blocker)
