# Copyright (c) 2026 Rayakame
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
"""Validates built wheel and sdist archives before publication."""

from __future__ import annotations

import argparse
import logging
import pathlib
import tarfile
import typing
import zipfile

if typing.TYPE_CHECKING:
    import collections.abc

__all__ = ["problems"]

_LOGGER: typing.Final[logging.Logger] = logging.getLogger("tools.check_dist")
_PACKAGE_NEEDS: typing.Final = (
    "cord_mcp/__init__.py",
    "cord_mcp/cli.py",
    "cord_mcp/py.typed",
    "cord_mcp/discord/__init__.py",
    "cord_mcp/discord/__init__.pyi",
    "cord_mcp/discord/py.typed",
    "cord_mcp/discord/serde.py",
    "cord_mcp/discord/internal/enums.pyi",
    "cord_mcp/discord/internal/fast_protocol.pyi",
    "cord_mcp/mcp/server.py",
    "cord_mcp/runtime/engine.py",
    "cord_mcp/store/message_store.py",
)
_SDIST_NEEDS: typing.Final = ("LICENSE", "PKG-INFO", "README.md", "pyproject.toml", *_PACKAGE_NEEDS)
_SDIST_MAY_HOLD: typing.Final = frozenset({*_SDIST_NEEDS, ".gitignore"})


def problems(dist: pathlib.Path) -> collections.abc.Sequence[str]:
    """Return a list of packaging defects in `dist`, or an empty list if clean."""
    wheels = sorted(dist.glob("*.whl"))
    sdists = sorted(dist.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        return [f"{dist} should hold one wheel and one sdist, got {[p.name for p in (*wheels, *sdists)]}"]

    metadata = "-".join(wheels[0].name.split("-")[:2]) + ".dist-info/"
    with zipfile.ZipFile(wheels[0]) as wheel:
        in_wheel = [name for name in wheel.namelist() if not name.endswith("/") and not name.startswith(metadata)]

    root = sdists[0].name.removesuffix(".tar.gz") + "/"
    with tarfile.open(sdists[0]) as sdist:
        in_sdist = [member.name.removeprefix(root) for member in sdist.getmembers() if member.isfile()]

    return [
        *_compare(wheels[0].name, in_wheel, _PACKAGE_NEEDS, frozenset()),
        *_compare(sdists[0].name, in_sdist, _SDIST_NEEDS, _SDIST_MAY_HOLD),
    ]


def _compare(
    archive: str, files: collections.abc.Sequence[str], needs: collections.abc.Sequence[str], may_hold: frozenset[str]
) -> list[str]:
    present = set(files)
    found = [f"{archive} lacks {name}" for name in needs if name not in present]
    found.extend(
        f"{archive} holds unexpected file {name}" for name in sorted(present - may_hold) if not _in_package(name)
    )
    return found


def _in_package(name: str) -> bool:
    return name.startswith("cord_mcp/") and (
        name.endswith((".py", ".pyi")) or name in {"cord_mcp/py.typed", "cord_mcp/discord/py.typed"}
    )


def main() -> None:
    """CLI entrypoint for `python -m tools.check_dist <dist_dir>`."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description="Check built wheel and sdist archives before upload.")
    parser.add_argument("dist", type=pathlib.Path)
    dist = parser.parse_args().dist
    found = problems(dist)
    for problem in found:
        _LOGGER.error(problem)
    if found:
        raise SystemExit(1)
    _LOGGER.info("%s holds a valid wheel and sdist with expected contents.", dist)


if __name__ == "__main__":
    main()
