"""A fake Substance Remote Engine speaking the protocol of the real one (render/sre_protocol.py).

It describes the graphs of a package from the add-on's own parser, writes small PNG files when
rendering (the color depends on the input values, so changes are visible in the files) and posts
the results back like the engine. Like the real engine it crashes when a render request does not
list every output of the graph.
"""
import hashlib
import http.client
import json
import os
import socketserver
import struct
import threading
import uuid as uuid_module
import zlib

ENGINE_TYPES = {
    0: "float", 1: "float2", 2: "float3", 3: "float4", 4: "integer", 5: "image", 6: "string", 7: "font",
    8: "integer2", 9: "integer3", 10: "integer4",
}


def write_png(path, width, height, rgba):
    row = b"\x00" + bytes(rgba) * width
    raw = row * height
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)))
        f.write(chunk(b"IDAT", zlib.compress(raw, 1)))
        f.write(chunk(b"IEND", b""))


def png_size(path):
    with open(path, "rb") as f:
        return struct.unpack(">II", f.read(24)[16:24])


def _engine_value(engine_type, default):
    if engine_type in ("image", "string", "font"):
        return default or ""
    if default is None:
        default = 0
    if isinstance(default, str):
        default = default.replace("$NUM:", "")
        default = [float(x) for x in default.split(",") if x]
    values = default if isinstance(default, list) else [default]
    is_int = engine_type.startswith("integer")
    values = [int(v) if is_int else float(v) for v in values]
    size = int(engine_type[-1]) if engine_type[-1].isdigit() else 1
    return values[0] if size == 1 else (values + [values[-1]] * size)[:size]


def describe_package(package):
    """Graphs of a parsed package (``SbsarPackageData``) as the engine reports them."""
    graphs = []
    for index, graph in enumerate(package.graphs):
        inputs = []
        for m_input in graph.inputs:
            engine_type = ENGINE_TYPES.get(int(m_input.type), "float")
            value = _engine_value(engine_type, m_input.default)
            inputs.append({
                "id": int(m_input.uid), "identifier": m_input.identifier, "type": engine_type,
                "value": value, "defaultValue": value,
            })
        outputs = [{"identifier": o.identifier, "format": 0, "uid": int(o.uid)} for o in graph.outputs]
        graphs.append({"index": index, "packageUrl": graph.pkgUrl, "label": graph.label or graph.pkgUrl,
                       "inputs": inputs, "outputs": outputs})
    return graphs


class FakeSre:
    def __init__(self, describe, port=0):
        """``describe(path)`` returns the graphs of a package (see ``describe_package``)."""
        self.describe = describe
        self.messages = []
        self.substances = {}
        self.clients = {}
        self.crashed = False
        self.render_delay = 0.0
        self.render_delays = []  # delay of each next render, render_delay once empty
        self.fail_outputs = set()
        self._lock = threading.Lock()
        fake = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                raw = b""
                while True:
                    chunk = self.request.recv(65536)
                    if not chunk:
                        return
                    raw += chunk
                    try:
                        message = json.loads(raw.decode("utf-8"))
                        break
                    except ValueError:
                        continue
                response = fake.handle(message)
                if response is not None:
                    self.request.sendall(json.dumps(response).encode("utf-8"))

        socketserver.ThreadingTCPServer.allow_reuse_address = True
        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", port), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    def operations(self, operation=None):
        with self._lock:
            return [m for m in self.messages if operation is None or m["operation"] == operation]

    # -- protocol -------------------------------------------------------------------------------

    def handle(self, message):
        with self._lock:
            self.messages.append(message)
        operation = message.get("operation")
        data = message.get("data") or {}
        handler = {10: self._add_client, 11: self._remove_client, 20: self._load, 21: self._remove,
                   24: self._update, 25: self._render}.get(operation)
        if handler is None:
            return {"code": 512, "type": 3, "message": "operation not supported", "data": {}}
        return handler(data)

    @staticmethod
    def _ok(data=None, message="ok"):
        return {"code": 0, "type": 1, "message": message, "data": data or {}}

    def _add_client(self, data):
        app = data["app"]
        self.clients[app["pid"]] = app
        return self._ok()

    def _remove_client(self, data):
        self.clients.pop(data["app"]["pid"], None)
        if self.clients:
            return {"code": 542, "type": 1, "data": {},
                    "message": "still in use by [{}] application(s)".format(len(self.clients))}
        return self._ok()

    def _load(self, data):
        substance = data["substance"]
        path = substance["file"]
        if not os.path.isfile(path):
            return {"code": 551, "type": 3, "message": "file not found {}".format(path), "data": {}}
        graphs = self.describe(path)
        for graph in graphs:
            for m_input in graph["inputs"]:
                if m_input["identifier"] == "$outputsize":
                    m_input["value"] = m_input["defaultValue"] = substance["$outputsize"]
                if m_input["identifier"] == "normal_format":
                    m_input["value"] = m_input["defaultValue"] = substance["normal_format"]
        uuid = str(uuid_module.uuid4()).upper()
        self.substances[uuid] = {"file": path, "name": substance["name"], "graphs": graphs}
        return self._ok({"uuid": uuid, "name": substance["name"], "filepath": path, "graphs": graphs})

    def _remove(self, data):
        self.substances.pop(data["substance"]["uuid"], None)
        return self._ok()

    def _graph(self, data):
        substance = self.substances.get(data["substance"]["uuid"])
        if substance is None:
            return None, None
        index = data["substance"]["graph_idx"]
        return substance, next((g for g in substance["graphs"] if g["index"] == index), None)

    def _update(self, data):
        substance, graph = self._graph(data)
        if graph is None:
            return {"code": 559, "type": 3, "message": "uuid not found", "data": {}}
        for m_input in graph["inputs"]:
            if m_input["id"] == data["input"]["id"]:
                m_input["value"] = data["input"]["value"]
                return self._ok({"graph": graph})
        return {"code": 560, "type": 3, "message": "input not found", "data": {}}

    def _render(self, data):
        substance, graph = self._graph(data)
        if graph is None:
            return {"code": 559, "type": 3, "message": "uuid not found", "data": {}}
        requested = {o["identifier"]: o for o in data["render"]["outputs"]}
        if set(requested) != {o["identifier"] for o in graph["outputs"]}:
            # The real engine dies with "stoi: no conversion"
            self.crashed = True
            threading.Thread(target=self.stop, daemon=True).start()
            return None
        delay = self.render_delays.pop(0) if self.render_delays else self.render_delay
        values = {i["identifier"]: i["value"] for i in graph["inputs"]}
        threading.Thread(target=self._finish_render, args=(data, substance, graph, requested, values, delay),
                         daemon=True).start()
        return self._ok(message="added to the render queue")

    def _finish_render(self, data, substance, graph, requested, values, delay):
        if delay:
            threading.Event().wait(delay)
        os.makedirs(data["render"]["path"], exist_ok=True)
        size = values.get("$outputsize", [8, 8])
        width, height = 2 ** int(size[0]), 2 ** int(size[1])
        digest = hashlib.sha256(json.dumps(values, sort_keys=True).encode()).digest()
        outputs = []
        for output in graph["outputs"]:
            item = dict(requested[output["identifier"]])
            item["path"] = ""
            if item["enabled"] and output["identifier"] not in self.fail_outputs:
                ext = item["format"].lower()
                path = os.path.join(data["render"]["path"], "{}_{}_{}.{}".format(
                    substance["name"], graph["label"], output["identifier"], ext))
                write_png(path, width, height, digest[:3] + b"\xff")
                item["path"] = path
            outputs.append(item)
        payload = {"type": 1, "endpoint": "UNW4-UkJs-cxug-R2fK", "operation": 25, "data": {
            "app": {"host": data["app"]["host"], "port": data["app"]["port"]},
            "path": data["render"]["path"], "outputs": outputs,
            "substance": {"uuid": data["substance"]["uuid"], "name": substance["name"],
                          "graph": {"index": graph["index"], "label": graph["label"]}},
        }}
        body = json.dumps(payload)
        connection = http.client.HTTPConnection(data["app"]["host"], data["app"]["port"], timeout=10)
        try:
            connection.request("POST", "/", body, {"Content-Type": "application/json"})
            connection.getresponse().read()
        except OSError:
            pass  # the client is gone (a late result after the test ended)
        finally:
            connection.close()
