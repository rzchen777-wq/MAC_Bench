from __future__ import annotations

import abc
import functools
import importlib.util
import os
import platform
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import typing

from collections.abc import Collection, Mapping

from . import _ctx
from ._ctx import run_subprocess
from ._exceptions import FailedProcessError
from ._util import check_dependency


Installer = typing.Literal['pip', 'uv']

INSTALLERS = typing.get_args(Installer)


class IsolatedEnv(typing.Protocol):
    """Isolated build environment ABC."""

    @property
    @abc.abstractmethod
    def python_executable(self) -> str:
        """The Python executable of the isolated environment."""

    @abc.abstractmethod
    def make_extra_environ(self) -> Mapping[str, str] | None:
        """Generate additional env vars specific to the isolated environment."""


def _has_dependency(name: str, minimum_version_str: str | None = None, /, **distargs: object) -> bool | None:
    """
    Given a path, see if a package is present and return True if the version is
    sufficient for build, False if it is not, None if the package is missing.
    """
    raise NotImplementedError("Implement capability: _has_dependency")


class DefaultIsolatedEnv(IsolatedEnv):
    """
    Isolated environment which supports several different underlying implementations.
    """

    def __init__(
        self,
        *,
        installer: Installer = 'pip',
    ) -> None:
        raise NotImplementedError("Implement capability: DefaultIsolatedEnv.__init__")

    def __enter__(self) -> DefaultIsolatedEnv:
        raise NotImplementedError("Implement capability: DefaultIsolatedEnv.__enter__")

    def __exit__(self, *args: object) -> None:
        raise NotImplementedError("Implement capability: DefaultIsolatedEnv.__exit__")

    @property
    def path(self) -> str:
        """The location of the isolated build environment."""
        raise NotImplementedError("Implement capability: DefaultIsolatedEnv.path")

    @property
    def python_executable(self) -> str:
        """The python executable of the isolated build environment."""
        raise NotImplementedError("Implement capability: DefaultIsolatedEnv.python_executable")

    def make_extra_environ(self) -> dict[str, str]:
        raise NotImplementedError("Implement capability: DefaultIsolatedEnv.make_extra_environ")

    def install(self, requirements: Collection[str]) -> None:
        """
        Install packages from PEP 508 requirements in the isolated build environment.

        :param requirements: PEP 508 requirement specification to install

        :note: Passing non-PEP 508 strings will result in undefined behavior, you *should not* rely on it. It is
               merely an implementation detail, it may change any time without warning.
        """
        raise NotImplementedError("Implement capability: DefaultIsolatedEnv.install")


class _EnvBackend(typing.Protocol):  # pragma: no cover
    python_executable: str
    scripts_dir: str

    def create(self, path: str) -> None: ...

    def install_requirements(self, requirements: Collection[str]) -> None: ...

    @property
    def display_name(self) -> str: ...


class _PipBackend(_EnvBackend):
    def __init__(self) -> None:
        raise NotImplementedError("Implement capability: _PipBackend.__init__")

    @functools.cached_property
    def _has_valid_outer_pip(self) -> bool | None:
        """
        This checks for a valid global pip. Returns None if pip is missing, False
        if pip is too old, and True if it can be used.
        """
        # Version to have added the `--python` option.
        raise NotImplementedError("Implement capability: _PipBackend._has_valid_outer_pip")

    @functools.cached_property
    def _has_virtualenv(self) -> bool:
        """
        virtualenv might be incompatible if it was installed separately
        from build. This verifies that virtualenv and all of its
        dependencies are installed as required by build.
        """
        raise NotImplementedError("Implement capability: _PipBackend._has_virtualenv")

    @staticmethod
    def _get_minimum_pip_version_str() -> str:
        raise NotImplementedError("Implement capability: _PipBackend._get_minimum_pip_version_str")

    def create(self, path: str) -> None:
        raise NotImplementedError("Implement capability: _PipBackend.create")

    def install_requirements(self, requirements: Collection[str]) -> None:
        # pip does not honour environment markers in command line arguments
        # but it does from requirement files.
        raise NotImplementedError("Implement capability: _PipBackend.install_requirements")

    @property
    def display_name(self) -> str:
        raise NotImplementedError("Implement capability: _PipBackend.display_name")


class _UvBackend(_EnvBackend):
    def create(self, path: str) -> None:
        raise NotImplementedError("Implement capability: _UvBackend.create")

    def install_requirements(self, requirements: Collection[str]) -> None:
        raise NotImplementedError("Implement capability: _UvBackend.install_requirements")

    @property
    def display_name(self) -> str:
        raise NotImplementedError("Implement capability: _UvBackend.display_name")


@functools.lru_cache(maxsize=None)
def _fs_supports_symlink() -> bool:
    """Return True if symlinks are supported"""
    # Using definition used by venv.main()
    raise NotImplementedError("Implement capability: _fs_supports_symlink")


def _find_executable_and_scripts(path: str) -> tuple[str, str, str]:
    """
    Detect the Python executable and script folder of a virtual environment.

    :param path: The location of the virtual environment
    :return: The Python executable, script folder, and purelib folder
    """
    raise NotImplementedError("Implement capability: _find_executable_and_scripts")


__all__ = [
    'IsolatedEnv',
    'DefaultIsolatedEnv',
]
