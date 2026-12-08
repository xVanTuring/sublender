"""Rendering with the Substance Remote Engine of the Substance 3D Integration Tools.

The engine is a local server (started on demand, kept running): a sbsar is loaded once per
material, only the changed parameters are sent, rendered files are announced by a POST to a small
HTTP server of the add-on. No bpy here: the add-on side is in ``render/backend.py``.
"""
import asyncio
import atexit
import dataclasses
import http.server
import json
import logging
import os
import platform
import shutil
import socket
import stat
import subprocess
import tempfile
import threading
import typing

from . import sre_protocol as proto
from .sre_protocol import SreError

log = logging.getLogger(__name__)

TYPE_ERROR = 3
CODE_ALREADY_CONNECTED = 540
# Answer to removing a client while other applications still use the engine (it exits with the last one)
CODE_STILL_IN_USE = 542
# The engine does not know this client or package: it was restarted, by someone else maybe
CODES_STATE_LOST = (543, 559)


class EngineLost(SreError):
    """The connection to the engine failed: it is not running anymore."""


@dataclasses.dataclass(frozen=True)
class EngineConfig:
    toolkit_dir: str
    engine: str = "CPU"  # the add-on's default is the GPU engine of the platform, see consts
    cores: int = 32
    memory_mb: int = 2048


@dataclasses.dataclass(frozen=True)
class OutputRequest:
    identifier: str
    file_stem: str
    format: str = "png"
    bit_depth: str = "0"


@dataclasses.dataclass
class _Graph:
    index: int
    inputs: typing.Dict[str, dict]
    outputs: typing.List[str]
    pixel_formats: typing.Dict[str, int]


@dataclasses.dataclass
class _Instance:
    uuid: str
    package_path: str
    mtime: float
    graphs: typing.Dict[str, _Graph]
    # Modification time of the files given to image inputs: an edited file is sent again
    image_mtimes: typing.Dict[str, typing.Optional[float]] = dataclasses.field(default_factory=dict)


def _mtime(path: str) -> typing.Optional[float]:
    try:
        return os.path.getmtime(path)
    except (OSError, TypeError, ValueError):
        return None


def _parse_graphs(raw_graphs) -> typing.Dict[str, _Graph]:
    graphs = {}
    for raw in raw_graphs or []:
        outputs = raw.get("outputs") or []
        graphs[raw.get("packageUrl", "")] = _Graph(
            index=int(raw.get("index", 0)),
            inputs={i["identifier"]: i for i in raw.get("inputs") or [] if "identifier" in i},
            outputs=[o["identifier"] for o in outputs if "identifier" in o],
            pixel_formats={o["identifier"]: int(o.get("format") or 0) for o in outputs if "identifier" in o},
        )
    return graphs


def _check(response) -> dict:
    if not isinstance(response, dict):
        raise SreError("Invalid response of the Substance engine")
    if response.get("type") == TYPE_ERROR and response.get("code") != CODE_ALREADY_CONNECTED:
        raise SreError(response.get("message") or "Substance engine error {}".format(response.get("code")))
    return response


class _CallbackServer:
    """HTTP server the engine posts its results to, it runs in a thread."""

    def __init__(self, on_message):
        class Handler(http.server.BaseHTTPRequestHandler):
            def _local(self):
                return self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")

            def do_POST(self):
                if not self._local():
                    self.send_response(403)
                    self.end_headers()
                    return
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self.send_response(200)
                self.end_headers()
                try:
                    payload = json.loads(body.decode("utf-8"))
                except ValueError:
                    return
                on_message(payload)

            def do_GET(self):
                self.send_response(200)
                self.end_headers()

            do_HEAD = do_GET
            do_PATCH = do_GET

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer((proto.HOST, 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, name="sublender-sre", daemon=True)
        self.thread.start()

    @property
    def port(self) -> int:
        return self.server.server_address[1]

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def _folder_key(path) -> str:
    # realpath: the engine may report /private/var/... for /var/... (macOS temp folders)
    return os.path.normcase(os.path.realpath(path)) if isinstance(path, str) and path else ""


class Session:
    def __init__(self, host: str = proto.HOST, port: int = proto.PORT):
        self.host = host
        self.port = port
        self.process: typing.Optional[subprocess.Popen] = None  # only an engine started here
        self.process_config: typing.Optional[EngineConfig] = None
        self.connected = False
        self.instances: typing.Dict[str, _Instance] = {}
        self.stale_uuids: typing.List[str] = []
        self.pending: typing.Dict[tuple, asyncio.Future] = {}
        self.callbacks: typing.Optional[_CallbackServer] = None
        self.loop: typing.Optional[asyncio.AbstractEventLoop] = None
        self._lock: typing.Optional[asyncio.Lock] = None
        self._lock_loop = None

    # -- requests ---------------------------------------------------------------------------------

    def _app(self) -> dict:
        app = {"pid": os.getpid()}
        if self.callbacks is not None:
            app.update(host=proto.HOST, port=self.callbacks.port, key=proto.CLIENT_KEY, name=proto.CLIENT_NAME)
        return app

    async def request(self, endpoint: str, operation: int, data: dict, request_type: int = proto.TYPE_SYNC,
                      timeout: float = 60.0) -> dict:
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_connection(self.host, self.port), timeout)
        except (OSError, asyncio.TimeoutError) as e:
            self._lost()
            raise EngineLost("The Substance engine is not reachable: {}".format(e)) from e
        try:
            writer.write(proto.message(endpoint, operation, data, request_type))
            await writer.drain()
            raw = b""
            while True:
                chunk = await asyncio.wait_for(reader.read(65536), timeout)
                if not chunk:
                    break
                raw += chunk
                try:
                    # The engine may keep the connection open: done once the json is complete
                    response = json.loads(raw.decode("utf-8"))
                except ValueError:
                    continue
                if isinstance(response, dict) and response.get("code") in CODES_STATE_LOST:
                    self._lost()
                    raise EngineLost(response.get("message") or "The Substance engine was restarted")
                return _check(response)
        except (OSError, asyncio.TimeoutError) as e:
            self._lost()
            raise EngineLost("The connection to the Substance engine failed: {}".format(e)) from e
        finally:
            writer.close()
        self._lost()
        raise EngineLost("The Substance engine closed the connection")

    # -- engine process -------------------------------------------------------------------------

    async def _port_open(self) -> bool:
        try:
            _, writer = await asyncio.wait_for(asyncio.open_connection(self.host, self.port), 1.0)
        except (OSError, asyncio.TimeoutError):
            return False
        writer.close()
        return True

    def _start_process(self, config: EngineConfig):
        binary = proto.engine_binary(config.toolkit_dir)
        if not os.path.isfile(binary):
            raise SreError("Substance 3D Integration Tools not found: {}".format(binary))
        if platform.system() != "Windows" and not os.access(binary, os.X_OK):
            try:
                os.chmod(binary, os.stat(binary).st_mode | stat.S_IEXEC)
            except OSError as e:
                raise SreError("{} is not executable: {}".format(binary, e)) from e
        kwargs = {}
        if platform.system() == "Windows":
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | 0x08000000  # CREATE_NO_WINDOW
        else:
            kwargs["start_new_session"] = True
        log.info("starting the Substance engine %s (%s)", binary, config.engine)
        # The engine logs every message: never PIPE its output without reading it
        try:
            self.process = subprocess.Popen(
                [binary, "-p={}".format(self.port), "-e={}".format(config.engine), "-c={}".format(config.cores),
                 "-mb={}".format(config.memory_mb)],
                cwd=config.toolkit_dir, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, **kwargs,
            )
        except OSError as e:
            raise SreError("The Substance engine could not be started: {}".format(e)) from e
        self.process_config = config

    def _stop_process(self, timeout: float = 2.0):
        process, self.process = self.process, None
        if process is None or process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout)
        except subprocess.TimeoutExpired:
            process.kill()

    async def _stop_process_async(self):
        """Like ``_stop_process`` without blocking Blender while the engine exits."""
        process, self.process = self.process, None
        if process is None or process.poll() is not None:
            return
        process.terminate()
        for _ in range(30):
            if process.poll() is not None:
                return
            await asyncio.sleep(0.1)
        process.kill()

    async def ensure_engine(self, config: EngineConfig):
        self.loop = asyncio.get_running_loop()
        if self.callbacks is None:
            try:
                self.callbacks = _CallbackServer(self._on_callback)
            except OSError as e:
                raise SreError("No local port for the results of the Substance engine: {}".format(e)) from e
        if self.process is not None and self.process.poll() is not None:
            # The engine started here exited: whatever runs on the port now is someone else's
            self.process = None
            self._lost()
        own_running = self.process is not None
        if own_running and self.process_config != config:
            # The engine settings changed: start it again with them
            self._lost()
            await self._stop_process_async()
            own_running = False
        if self.connected and (self.process is None or own_running):
            return
        if not await self._port_open():
            self._lost()
            self._start_process(config)
            deadline = self.loop.time() + 60
            while not await self._port_open():
                if self.process.poll() is not None:
                    raise SreError("The Substance engine exited with code {}".format(self.process.returncode))
                if self.loop.time() > deadline:
                    raise SreError("The Substance engine did not start")
                await asyncio.sleep(0.2)
        await self.request(proto.ENDPOINT_SYSTEM, proto.OP_ADD_CLIENT, {"app": self._app()})
        self.connected = True

    # -- rendering callbacks ---------------------------------------------------------------------

    def _on_callback(self, payload):
        """Called in the thread of the HTTP server."""
        loop = self.loop
        if loop is None or loop.is_closed():
            return
        try:
            loop.call_soon_threadsafe(self._dispatch, payload)
        except RuntimeError:
            pass

    def _dispatch(self, payload):
        if not isinstance(payload, dict) or payload.get("endpoint") != proto.ENDPOINT_RENDER:
            return
        data = payload.get("data") or {}
        # Every render has its own folder: a late result of an abandoned render matches nothing
        future = self.pending.get(_folder_key(data.get("path")))
        if future is not None and not future.done():
            future.set_result(data)

    def _lost(self):
        """The engine is gone: everything it had loaded is gone with it."""
        self.connected = False
        self.instances.clear()
        self.stale_uuids.clear()
        pending, self.pending = self.pending, {}
        for future in pending.values():
            if not future.done():
                future.set_exception(EngineLost("The Substance engine stopped"))
                # Nobody waits for it when the render request itself failed: no "never retrieved" log
                future.exception()

    async def _wait(self, future: asyncio.Future, timeout: float) -> dict:
        deadline = self.loop.time() + timeout
        waited = 0
        while True:
            remaining = deadline - self.loop.time()
            if remaining <= 0:
                raise SreError("The Substance engine did not finish rendering in {} seconds".format(int(timeout)))
            try:
                return await asyncio.wait_for(asyncio.shield(future), min(1.0, remaining))
            except asyncio.TimeoutError:
                waited += 1
                if self.process is not None:
                    stopped = self.process.poll() is not None
                else:
                    # Started by someone else (e.g. Adobe's add-on): only its port tells it still runs
                    stopped = waited % 5 == 0 and not await self._port_open()
                if stopped:
                    self._lost()
                    raise EngineLost("The Substance engine stopped while rendering")

    # -- packages -------------------------------------------------------------------------------

    async def _remove(self, uuid: str):
        try:
            await self.request(proto.ENDPOINT_SUBSTANCE, proto.OP_REMOVE,
                               {"app": {"pid": os.getpid()}, "substance": {"uuid": uuid}})
        except EngineLost:
            raise
        except SreError as e:
            log.debug("removing %s: %s", uuid, e)

    async def _instance(self, key: str, package_path: str, values: dict) -> _Instance:
        package_path = os.path.normpath(os.path.abspath(package_path))
        try:
            mtime = os.path.getmtime(package_path)
        except OSError:
            raise SreError("Package not found: {}".format(package_path)) from None
        instance = self.instances.get(key)
        if instance is not None and instance.package_path == package_path and instance.mtime == mtime:
            return instance
        if instance is not None:
            del self.instances[key]
            await self._remove(instance.uuid)
        # Loading needs these two, the engine takes them as the defaults of the package
        output_size = proto.to_engine_value("integer2", values.get("$outputsize", [8, 8]))
        normal_format = proto.to_engine_value("integer", values.get("normal_format", 1))
        response = await self.request(proto.ENDPOINT_SUBSTANCE, proto.OP_LOAD, {
            "app": {"pid": os.getpid()},
            "substance": {"name": "sublender", "file": package_path, "$outputsize": output_size,
                          "normal_format": normal_format},
        }, timeout=300.0)
        data = response.get("data") or {}
        if not data.get("uuid"):
            raise SreError("The Substance engine could not load {}".format(package_path))
        instance = _Instance(uuid=data["uuid"], package_path=package_path, mtime=mtime,
                             graphs=_parse_graphs(data.get("graphs")))
        self.instances[key] = instance
        return instance

    async def _update(self, instance: _Instance, graph: _Graph, engine_input: dict, value):
        response = await self.request(proto.ENDPOINT_SUBSTANCE, proto.OP_UPDATE, {
            "app": {"pid": os.getpid()},
            "substance": {"uuid": instance.uuid, "graph_idx": graph.index},
            "input": {"id": engine_input["id"], "identifier": engine_input["identifier"],
                      "type": engine_input["type"], "value": value},
        })
        engine_input["value"] = value
        inputs = ((response.get("data") or {}).get("graph") or {}).get("inputs")
        if inputs:
            graph.inputs = {i["identifier"]: i for i in inputs if "identifier" in i}

    async def _sync(self, instance: _Instance, graph: _Graph, values: dict):
        changes = proto.changed_inputs(graph.inputs, values)
        changed = {engine_input["identifier"] for engine_input, _ in changes}
        for identifier, engine_input in list(graph.inputs.items()):
            if engine_input.get("type") != "image" or identifier in changed:
                continue
            path = values.get(identifier)
            if not path or instance.image_mtimes.get(identifier) in (None, _mtime(path)):
                continue
            # Same file, edited since it was sent: the engine keeps the image it read, send it again
            await self._update(instance, graph, engine_input, proto.IMAGE_NONE)
            changes.append((graph.inputs.get(identifier, engine_input), path))
        for engine_input, value in changes:
            await self._update(instance, graph, engine_input, value)
            if engine_input.get("type") == "image":
                instance.image_mtimes[engine_input["identifier"]] = _mtime(value) if value != proto.IMAGE_NONE else None

    def _lock_for_loop(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if self._lock is None or self._lock_loop is not loop:
            self._lock = asyncio.Lock()
            self._lock_loop = loop
        return self._lock

    async def render(self, key: str, package_path: str, graph_url: str, values: dict,
                     outputs: typing.List[OutputRequest], target_dir: str, config: EngineConfig,
                     timeout: float = 600.0) -> typing.Dict[str, typing.Optional[str]]:
        """Render ``outputs`` of a graph with the given input values into ``target_dir``.

        ``key`` names the engine side instance of the package (one per material): its values
        stay loaded, only the changed ones are sent next time. ``values`` maps input identifiers
        to the wanted values, inputs left out keep the value they have in the engine, so give
        the defaults of the package for the inputs the user did not change.
        Returns the file of every requested output, ``None`` for the ones that failed.
        """
        # One request at a time: the engine renders one graph at a time anyway and a material
        # must not change while it renders
        async with self._lock_for_loop():
            arguments = (key, package_path, graph_url, values, outputs, target_dir, config, timeout)
            try:
                return await self._render_reported(*arguments)
            except EngineLost:
                # Stopped or restarted since the last render: start it again once
                log.info("the Substance engine was lost, starting it again")
                return await self._render_reported(*arguments)

    async def _render_reported(self, *arguments):
        """``_render`` raising only ``SreError``: every failure is reported to the user."""
        try:
            return await self._render(*arguments)
        except SreError:
            raise
        except (OSError, ValueError, TypeError, KeyError) as e:
            log.exception("rendering with the Substance engine failed")
            raise SreError("{}: {}".format(type(e).__name__, e)) from e

    async def _render(self, key, package_path, graph_url, values, outputs, target_dir, config, timeout):
        await self.ensure_engine(config)
        stale, self.stale_uuids = self.stale_uuids, []
        for uuid in stale:
            await self._remove(uuid)
        instance = await self._instance(key, package_path, values)
        graph = instance.graphs.get(graph_url)
        if graph is None:
            raise SreError("Graph {} not found in {}".format(graph_url, package_path))
        await self._sync(instance, graph, values)

        work_dir = os.path.join(target_dir, ".sre")
        os.makedirs(work_dir, exist_ok=True)
        # Left by late results of abandoned renders; renders run one at a time, none is in use
        for name in os.listdir(work_dir):
            if name.startswith("render_"):
                shutil.rmtree(os.path.join(work_dir, name), ignore_errors=True)
        tmp_dir = tempfile.mkdtemp(prefix="render_", dir=work_dir)
        try:
            return await self._render_into(instance, graph, outputs, target_dir, tmp_dir, timeout)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    async def _render_into(self, instance, graph, outputs, target_dir, tmp_dir, timeout):
        requested = {output.identifier: output for output in outputs}
        engine_outputs = []
        # Every output must be listed, the engine crashes when some are missing
        for identifier in graph.outputs:
            output = requested.get(identifier)
            engine_format = proto.output_format(output.format if output else "png")
            engine_outputs.append({
                "identifier": identifier,
                "enabled": output is not None,
                "format": engine_format,
                "bitdepth": proto.output_bit_depth(engine_format, output.bit_depth if output else "0",
                                                   graph.pixel_formats.get(identifier, 0)),
            })
        future = self.loop.create_future()
        pending_key = _folder_key(tmp_dir)
        self.pending[pending_key] = future
        try:
            await self.request(proto.ENDPOINT_SUBSTANCE, proto.OP_RENDER, {
                "app": self._app(),
                "substance": {"uuid": instance.uuid, "graph_idx": graph.index},
                "render": {"path": tmp_dir, "outputs": engine_outputs},
            }, request_type=proto.TYPE_ASYNC)
            data = await self._wait(future, timeout)
        finally:
            if self.pending.get(pending_key) is future:
                del self.pending[pending_key]

        rendered = {o.get("identifier"): o.get("path") for o in data.get("outputs") or []}
        results: typing.Dict[str, typing.Optional[str]] = {}
        for identifier, output in requested.items():
            path = rendered.get(identifier)
            if not path or not os.path.isfile(path):
                results[identifier] = None
                continue
            target = os.path.join(target_dir, "{}.{}".format(output.file_stem, output.format))
            os.replace(path, target)
            results[identifier] = target
        return results

    # -- lifetime ---------------------------------------------------------------------------------

    def prune(self, keep: typing.Iterable[str]):
        """Remove (with the next request) the packages loaded for keys not in ``keep``: deleted materials."""
        keep = set(keep)
        for key in [key for key in self.instances if key not in keep]:
            self.stale_uuids.append(self.instances.pop(key).uuid)

    def forget_instances(self):
        """A new file is loaded: its materials are new, remove the loaded packages later."""
        self.stale_uuids.extend(instance.uuid for instance in self.instances.values())
        self.instances.clear()

    def shutdown(self, disconnect: bool = True):
        """Disconnect, stop the engine started here unless other applications use it.

        ``disconnect`` is False when Adobe's add-on runs in this Blender: the engine knows clients by
        process id, removing ours would remove it too.
        """
        in_use = not disconnect
        if self.connected and disconnect:
            try:
                with socket.create_connection((self.host, self.port), timeout=1) as connection:
                    connection.settimeout(1)
                    connection.sendall(proto.message(proto.ENDPOINT_SYSTEM, proto.OP_REMOVE_CLIENT,
                                                     {"app": {"pid": os.getpid()}}))
                    response = json.loads(connection.recv(65536).decode("utf-8"))
                in_use = isinstance(response, dict) and response.get("code") == CODE_STILL_IN_USE
            except (OSError, ValueError):
                pass
        self.connected = False
        self.instances.clear()
        if in_use:
            # Left running for the others, it exits by itself when the last one disconnects
            self.process = None
        else:
            self._stop_process()
        if self.callbacks is not None:
            self.callbacks.close()
            self.callbacks = None


_session: typing.Optional[Session] = None


def get_session() -> Session:
    global _session
    if _session is None:
        _session = Session()
    return _session


def forget_instances():
    if _session is not None:
        _session.forget_instances()


def shutdown(disconnect: bool = True):
    global _session
    if _session is not None:
        session, _session = _session, None
        session.shutdown(disconnect)


atexit.register(shutdown)
