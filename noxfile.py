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
"""Nox automation pipeline for formatting, linting, typechecking, testing, and releasing cord-mcp."""

from __future__ import annotations

import pathlib
import re
import shutil
import tomllib
import typing

import nox

if typing.TYPE_CHECKING:
    import collections.abc

nox.options.sessions = ["reformat", "ruff", "slotscheck", "pyright", "ty", "codespell", "pytest", "audit", "build"]
nox.options.default_venv_backend = "uv"

PYTHON_PATHS = ["noxfile.py", "cord_mcp/", "tests/", "tools/"]


@nox.session(reuse_venv=True)
def reformat(session: nox.Session) -> None:
    """Format code and sort imports / `__all__` declarations."""
    sync(session, groups=["ruff"], self=True)
    session.run("ruff", "format", *PYTHON_PATHS, *session.posargs)
    session.run("ruff", "check", *PYTHON_PATHS, "--select", "I,RUF022", "--fix", *session.posargs)


@nox.session(name="format-check", reuse_venv=True)
def format_check(session: nox.Session) -> None:
    """Non-mutating format and import-order verification for CI."""
    sync(session, groups=["ruff"], self=True)
    session.run("ruff", "format", "--check", *PYTHON_PATHS, *session.posargs)
    session.run("ruff", "check", *PYTHON_PATHS, "--select", "I,RUF022", *session.posargs)


@nox.session(reuse_venv=True)
def ruff(session: nox.Session) -> None:
    """Run Ruff lint checks across source, tests, and build tools."""
    sync(session, groups=["ruff"], self=True)
    session.run("ruff", "check", *PYTHON_PATHS, *session.posargs)


@nox.session(reuse_venv=True)
def slotscheck(session: nox.Session) -> None:
    """Verify `__slots__` inheritance integrity across `cord_mcp`."""
    sync(session, groups=["slotscheck"], self=True)
    session.run("slotscheck", "-m", "cord_mcp", *session.posargs)


@nox.session(reuse_venv=True)
def pyright(session: nox.Session) -> None:
    """Run strict Pyright static type checking."""
    sync(session, groups=["pyright", "pytest", "nox"], self=True)
    session.run("pyright", *session.posargs)


@nox.session(reuse_venv=True)
def ty(session: nox.Session) -> None:
    """Run Astral's `ty` type checker."""
    sync(session, groups=["ty", "pytest", "nox"], self=True)
    session.run("ty", "check", *session.posargs)


@nox.session(reuse_venv=True)
def codespell(session: nox.Session) -> None:
    """Check source, tests, and documentation for common spelling mistakes."""
    sync(session, groups=["codespell"])
    session.run(
        "codespell", "cord_mcp", "tests", "tools", "README.md", "CONTRIBUTING.md", "SECURITY.md", *session.posargs
    )


@nox.session(reuse_venv=True)
def pytest(session: nox.Session) -> None:
    """Run full test suite with branch coverage and JUnit XML reporting."""
    sync(session, groups=["pytest"], self=True)
    junit = ["--junitxml=junit.xml", "-o", "junit_family=legacy"]
    try:
        session.run("coverage", "run", "-m", "pytest", *junit, *session.posargs)
    finally:
        session.run("coverage", "xml", "--quiet")


@nox.session
@nox.parametrize("resolution", ["lowest-direct", "highest"], ids=["lowest", "highest"])
def compat(session: nox.Session, resolution: str) -> None:
    """Test against both lowest-direct and highest allowed dependency resolutions on Python 3.15."""
    session.install("--resolution", resolution, "--group", "pytest", "--editable", ".")
    session.run("pytest", *session.posargs)


@nox.session(reuse_venv=True)
def audit(session: nox.Session) -> None:
    """Scan `uv.lock` against vulnerability advisory databases."""
    session.run("uv", "audit", "--preview-features", "audit-command", *session.posargs, external=True)


@nox.session(reuse_venv=True)
def build(session: nox.Session) -> None:
    """Build wheel and sdist artifacts and validate archive contents."""
    dist_dir = pathlib.Path("dist")
    if dist_dir.exists():
        shutil.rmtree(dist_dir)
    session.run("uv", "build", external=True)
    session.run("python", "-m", "tools.check_dist", "dist")


@nox.session(reuse_venv=True)
def release(session: nox.Session) -> None:
    """Bump package version across `pyproject.toml`, `__init__.py`, and `_about.py` and build changelog."""
    if len(session.posargs) != 1:
        session.error("Specify target version: nox -s release -- 0.2.0")
    sync(session, groups=["changelog"])

    session.run("uv", "version", "--no-sync", *session.posargs, external=True)
    with pathlib.Path("pyproject.toml").open("rb") as file:
        version = tomllib.load(file)["project"]["version"]

    for target_path, pattern, replacement in (
        (pathlib.Path("cord_mcp/__init__.py"), r'(?m)^__version__\s*=\s*"[^"]+"$', f'__version__ = "{version}"'),
        (
            pathlib.Path("cord_mcp/discord/_about.py"),
            r"(?m)^__version__: .*$",
            f'__version__: typing.Final[str] = "{version}"',
        ),
    ):
        text = target_path.read_text(encoding="utf-8")
        updated = re.sub(pattern, replacement, text, count=1)
        target_path.write_text(updated, encoding="utf-8")

    session.run("towncrier", "build", "--version", version, "--yes")


def sync(
    session: nox.Session,
    /,
    *,
    self: bool = False,
    extras: collections.abc.Sequence[str] = (),
    groups: collections.abc.Sequence[str] = (),
) -> None:
    """Install session dependencies via `uv sync --locked`."""
    if extras and not self:
        msg = "When specifying extras, set `self=True`."
        raise RuntimeError(msg)

    args: list[str] = []
    for extra in extras:
        args.extend(("--extra", extra))

    group_flag = "--group" if self else "--only-group"
    for group in groups:
        args.extend((group_flag, group))

    session.run_install(
        "uv", "sync", "--locked", *args, silent=True, env={"UV_PROJECT_ENVIRONMENT": session.virtualenv.location}
    )
