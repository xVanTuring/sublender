"""Messages and values of the Substance Remote Engine (Substance 3D Integration Tools).

The protocol is the one of Adobe's "Substance 3D add-on for Blender" (GPL-3.0): JSON messages
sent over TCP to the engine, rendering results posted back over HTTP to a server of the client.
Nothing here uses Blender data, it is unit tested without Blender.
"""
import json
import math
import os
import time
import typing

from .. import consts

HOST = "127.0.0.1"
PORT = 41646

ENDPOINT_SYSTEM = "Lwnd-CHcT-uJlw-YSw3"
ENDPOINT_SUBSTANCE = "m7ef-7gYN-zTGu-4D3w"
ENDPOINT_PRESET = "S4Aa-CHHa-IHib-bpY3"
ENDPOINT_RENDER = "UNW4-UkJs-cxug-R2fK"

OP_ADD_CLIENT = 10
OP_REMOVE_CLIENT = 11
OP_LOAD = 20
OP_REMOVE = 21
OP_UPDATE = 24
OP_RENDER = 25

TYPE_SYNC = 1
TYPE_ASYNC = 2

CODE_SUCCESS = 0

CLIENT_KEY = "SBL"
CLIENT_NAME = "Sublender"

# Output format of the add-on -> format name of the engine and its bit depths
FORMATS = {"png": "PNG", "jpg": "JPG", "tiff": "TIFF", "hdr": "HDR", "exr": "EXR"}
BIT_DEPTHS = {"PNG": (8, 16), "JPG": (8,), "TIFF": (8, 16, 32), "HDR": (32,), "EXR": (32,)}
# Bit of the engine's pixel format of an output telling it is 16 bits per channel
PIXEL_FORMAT_16I = 0x10

IMAGE_NONE = "NONE"


class SreError(Exception):
    """The engine is missing, stopped or refused a request."""


def engine_binary(toolkit_dir: str) -> str:
    return os.path.join(toolkit_dir, consts.sre_binary_name)


def message(endpoint: str, operation: int, data: dict, request_type: int = TYPE_SYNC) -> bytes:
    return json.dumps(
        {"type": request_type, "endpoint": endpoint, "operation": operation, "data": data, "timer": time.time()}
    ).encode("utf-8")


def output_format(add_on_format: str) -> str:
    return FORMATS.get(add_on_format, "PNG")


def output_bit_depth(engine_format: str, bit_depth: str, pixel_format: int = 0) -> str:
    """Bit depth of the engine for the add-on's output settings.

    ``bit_depth`` is the add-on's value: "0" (default of the output), "8", "16", "16f" or "32f".
    The default keeps 16 bits for outputs the graph computes with 16 bits, like sbsrender.
    """
    allowed = BIT_DEPTHS.get(engine_format, (8,))
    if bit_depth in ("8", "16"):
        wanted = int(bit_depth)
    elif bit_depth in ("16f", "32f"):
        wanted = 32
    else:
        wanted = 16 if pixel_format & PIXEL_FORMAT_16I else 8
    if wanted in allowed:
        return str(wanted)
    lower = [depth for depth in allowed if depth <= wanted]
    return str(max(lower) if lower else min(allowed))


def _numbers(value) -> list:
    if isinstance(value, str):
        text = value[len("$NUM:"):] if value.startswith("$NUM:") else value
        return [float(part) for part in text.split(",") if part.strip()]
    if isinstance(value, bool):
        return [int(value)]
    if isinstance(value, (int, float)):
        return [value]
    return list(value)


def to_engine_value(engine_type: str, value):
    """Convert a value of the add-on to the json value of an input of type ``engine_type``.

    ``value`` is a number, a sequence of numbers (bpy arrays too), a bool, a combo box item
    ("$NUM:2"), a comma separated string (library presets) or, for images and strings, text.
    """
    if engine_type == "image":
        return value if value else IMAGE_NONE
    if engine_type == "string":
        return "" if value is None else str(value)
    numbers = _numbers(value)
    if not numbers:
        raise ValueError("no value")
    is_int = engine_type.startswith("integer")
    size = int(engine_type[-1]) if engine_type[-1].isdigit() else 1
    numbers = [int(round(n)) if is_int else float(n) for n in numbers]
    if size == 1:
        return numbers[0]
    return (numbers + [numbers[-1]] * size)[:size]


def values_equal(a, b) -> bool:
    if isinstance(a, str) or isinstance(b, str):
        none = ("", IMAGE_NONE, None)
        if a in none and b in none:
            return True
        return a == b
    if a is None or b is None:
        # The engine did not report a value: send it
        return a is None and b is None
    a_list = a if isinstance(a, list) else [a]
    b_list = b if isinstance(b, list) else [b]
    if len(a_list) != len(b_list):
        return False
    return all(math.isclose(x, y, rel_tol=1e-6, abs_tol=1e-6) for x, y in zip(a_list, b_list))


def changed_inputs(engine_inputs: typing.Dict[str, dict], wanted: typing.Dict[str, typing.Any]) -> list:
    """``(engine_input, value)`` of every wanted value the engine does not have yet.

    ``engine_inputs`` are the inputs of a graph as the engine reported them, by identifier.
    Unknown identifiers and values that can't be converted are left out.
    """
    changes = []
    for identifier, value in wanted.items():
        engine_input = engine_inputs.get(identifier)
        if engine_input is None:
            continue
        try:
            engine_value = to_engine_value(engine_input["type"], value)
        except (TypeError, ValueError):
            continue
        if not values_equal(engine_input.get("value"), engine_value):
            changes.append((engine_input, engine_value))
    return changes
