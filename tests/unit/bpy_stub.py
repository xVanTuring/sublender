"""A minimal fake ``bpy`` so the pure Python parts of the add-on can be imported outside Blender.

Only what module level code and the tested functions touch is implemented. Everything that needs
real Blender behaviour is covered by the tests in ``tests/blender``.
"""
import os
import sys
import types


class PropertyDeferred:
    """Stand-in for ``bpy.props._PropertyDeferred``: records the property function and its arguments."""

    def __init__(self, function, keywords):
        self.function = function
        self.keywords = keywords

    def __repr__(self):
        return "<{} {}>".format(self.function, self.keywords)


def _property_function(name):
    def function(**kwargs):
        return PropertyDeferred(name, kwargs)

    function.__name__ = name
    return function


PROPERTY_FUNCTIONS = (
    "BoolProperty",
    "BoolVectorProperty",
    "IntProperty",
    "IntVectorProperty",
    "FloatProperty",
    "FloatVectorProperty",
    "StringProperty",
    "EnumProperty",
    "PointerProperty",
    "CollectionProperty",
    "RemoveProperty",
)


class _StructBase:
    """Base of every ``bpy.types`` class."""

    bl_rna = None

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)


def _module(name, **attrs):
    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    return module


def clean_name(name, *, replace="_"):
    # Same rule as bpy.path.clean_name: only ASCII letters and digits are kept (code points < 256)
    return "".join(c if (c.isascii() and c.isalnum()) or ord(c) > 255 else replace for c in name)


def install():
    """Insert the fake modules into ``sys.modules`` (idempotent) and return the ``bpy`` module."""
    if "bpy" in sys.modules and getattr(sys.modules["bpy"], "__sublender_stub__", False):
        return sys.modules["bpy"]

    bpy = _module("bpy", __sublender_stub__=True)

    props = _module("bpy.props")
    for name in PROPERTY_FUNCTIONS:
        setattr(props, name, _property_function(name))

    type_cache = {}

    def types_getattr(name):
        if name.startswith("__"):
            raise AttributeError(name)
        if name not in type_cache:
            type_cache[name] = type(name, (_StructBase,), {})
        return type_cache[name]

    bpy_types = _module("bpy.types")
    bpy_types.__getattr__ = types_getattr

    def register_class(cls):
        pass

    def unregister_class(cls):
        pass

    previews = _module("bpy.utils.previews", new=lambda: {}, remove=lambda _: None)
    utils = _module(
        "bpy.utils",
        register_class=register_class,
        unregister_class=unregister_class,
        previews=previews,
        escape_identifier=lambda s: s.replace("\\", "\\\\").replace('"', '\\"'),
    )

    def abspath(path, **_):
        if path.startswith("//"):
            return os.path.join(os.path.dirname(bpy.data.filepath), path[2:])
        return path

    path = _module(
        "bpy.path",
        clean_name=clean_name,
        abspath=abspath,
        relpath=lambda p, **_: p,
    )

    def persistent(function):
        function._bpy_persistent = True
        return function

    handlers = _module(
        "bpy.app.handlers",
        persistent=persistent,
        load_pre=[],
        load_post=[],
        save_pre=[],
        save_post=[],
        undo_post=[],
        redo_post=[],
    )
    app = _module(
        "bpy.app",
        version=(5, 0, 0),
        background=True,
        binary_path="/fake/blender",
        handlers=handlers,
    )

    data = types.SimpleNamespace(filepath="", materials=[], images=[])
    context = types.SimpleNamespace(preferences=types.SimpleNamespace(addons={}))

    class _Ops:
        def __getattr__(self, name):
            if name.startswith("__"):
                raise AttributeError(name)
            return _Ops()

        def __call__(self, *args, **kwargs):
            return {"FINISHED"}

    bpy.props = props
    bpy.types = bpy_types
    bpy.utils = utils
    bpy.path = path
    bpy.app = app
    bpy.data = data
    bpy.context = context
    bpy.ops = _Ops()

    class Color(list):
        pass

    class Vector(list):
        pass

    mathutils = _module("mathutils", Color=Color, Vector=Vector)

    class ImportHelper:
        pass

    bpy_extras = _module("bpy_extras")
    io_utils = _module("bpy_extras.io_utils", ImportHelper=ImportHelper)
    bpy_extras.io_utils = io_utils

    sys.modules.update(
        {
            "bpy": bpy,
            "bpy.props": props,
            "bpy.types": bpy_types,
            "bpy.utils": utils,
            "bpy.utils.previews": previews,
            "bpy.path": path,
            "bpy.app": app,
            "bpy.app.handlers": handlers,
            "mathutils": mathutils,
            "bpy_extras": bpy_extras,
            "bpy_extras.io_utils": io_utils,
        }
    )
    return bpy
