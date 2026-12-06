import asyncio
import logging
import os

from .. import parser, globalvar

log = logging.getLogger(__name__)


async def load_sbsar_to_dict_async(
        filepath: str, report=None
) -> parser.sbsarlite.SbsarPackageData | None:
    """Parse a sbsar file in a worker thread and cache the result in ``globalvar.sbsar_dict``.

    Returns ``None`` when the file is missing or can't be parsed, never raises for a bad file.
    """
    basename = os.path.basename(filepath)

    if report is not None:
        report({"INFO"}, f"Parsing sbsar {basename}")
    loop = asyncio.get_running_loop()
    try:
        sbs_package = await loop.run_in_executor(None, parse_sbsar_package, filepath)
    except Exception as e:  # noqa: BLE001 - a corrupted package must not break loading the others
        log.exception("Failed to parse %s", filepath)
        if report is not None:
            report({"ERROR"}, f"Failed to parse {basename}: {e}")
        sbs_package = None
    globalvar.sbsar_dict[filepath] = sbs_package
    if report is not None and sbs_package is not None:
        report({"INFO"}, f"Package {basename} is parsed")
    return sbs_package


async def load_sbsar_to_dict_with_path_async(filepath: str, report=None):
    return filepath, await load_sbsar_to_dict_async(filepath, report)


def parse_sbsar_package(filepath: str) -> parser.sbsarlite.SbsarPackageData | None:
    if not filepath or not os.path.exists(filepath):
        return None
    return parser.sbsarlite.parse_doc(filepath)
