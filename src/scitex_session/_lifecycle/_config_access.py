#!/usr/bin/env python3
# File: ./src/scitex_session/_lifecycle/_config_access.py
"""Which ``./config/*.yaml`` files a run actually read.

A session loads EVERY file under ``./config/`` into ``CONFIG`` at start, and
each load is a recorded run input (scitex-io's post-load hook). Most scripts
read one or two of those namespaces, so "every config file is an input" makes
a provenance graph that is correct but not minimal. This module records, per
run, which config-file namespaces the program read, and reports the files it
provably did not.

How
---
``CONFIG`` is a :class:`TrackedConfig`: a :class:`scitex_dict.DotDict` that
notes every top-level key it is asked for. A config file ``FOO.yaml`` is the
namespace ``CONFIG.FOO`` (scitex-io's ``load_configs``: filename stem, upper
case), so reading any part of it goes through one top-level access.

Guarantee (what an observer may rely on)
---------------------------------------
A file is reported in ``unread_files`` only when ALL of these hold:

1. it was loaded by the session's config loader and by nothing else in the
   run (any other ``scitex_io.load`` of the same file keeps it);
2. no operation on ``CONFIG`` named its namespace: attribute or item access,
   ``get``, ``in``, ``pop``, ``setdefault``, assignment or deletion;
3. no operation exposed ``CONFIG`` as a whole: iteration, ``keys`` /
   ``values`` / ``items``, ``len`` / truth value, ``to_dict``, ``copy``,
   ``str`` / ``repr`` / pretty printing, comparison, ``dir``, pickling or
   copying, or reaching the storage behind it (``_data``, ``__dict__``,
   ``vars``). Any of these marks EVERY config file read
   (``whole_read`` names the first such operation);
4. it is not ``IS_DEBUG.yaml``, which switches every ``DEBUG_`` value of
   every file and is therefore always read.

So a config value can reach the program only through an access that keeps its
file. What is NOT covered: code that opens the YAML file itself without
scitex-io (``open``/``yaml.safe_load``), which no recorder sees either way, and
object-level introspection that bypasses Python attribute lookup
(``object.__getattribute__(CONFIG, "_data")``).

Accesses made by the session itself (printing the header, saving
``CONFIGS/CONFIG.yaml`` at close) are not the program's and are not counted.

The report travels in the close metadata as ``config_access`` (see
:func:`finish_config_access`); provenance observers decide what to do with it.
"""

from __future__ import annotations

import inspect
import os
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, Optional, Set

import inspect
from scitex_dict import DotDict

#: Version of the ``config_access`` report (bump on an incompatible change).
SCHEMA = 1

#: Config namespaces that are read whether or not the program names them:
#: scitex-io's ``load_configs`` reads ``IS_DEBUG.yaml`` to decide whether every
#: ``DEBUG_<KEY>`` value replaces ``<KEY>`` in every file.
ALWAYS_READ = frozenset({"IS_DEBUG"})

#: Attributes that expose the storage behind a DotDict.
_STORAGE_ATTRS = frozenset({"_data", "__dict__"})

#: Code allowed to touch the storage without counting as a whole read: the
#: DotDict implementation and this module.
_INTERNAL_FILES = frozenset(
    os.path.normcase(os.path.abspath(f))
    for f in (inspect.getsourcefile(DotDict), __file__)
    if f
)


class ConfigAccess:
    """One run's record of config-file loads and config-namespace reads."""

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        #: realpath -> namespace (``Path(requested).stem.upper()``)
        self.files: Dict[str, str] = {}
        #: realpaths loaded while the config loader was NOT running
        self.loaded_elsewhere: Set[str] = set()
        self.read: Set[str] = set()
        #: First operation that exposed CONFIG as a whole (None = none yet).
        self.whole_read: Optional[str] = None
        self.loading = False
        self._paused = 0
        self._lock = threading.Lock()

    # -- loads (from scitex-io's post-load hook) ---------------------------
    def note_load(self, realpath: str, requested: str) -> None:
        with self._lock:
            if self.loading:
                self.files[realpath] = Path(requested).stem.upper()
            else:
                self.loaded_elsewhere.add(realpath)

    # -- reads (from TrackedConfig) ----------------------------------------
    @property
    def namespaces(self) -> Set[str]:
        return set(self.files.values())

    def mark(self, key: Any) -> None:
        if self._paused or not isinstance(key, str):
            return
        upper = key.upper()
        if upper in self.namespaces:
            self.read.add(upper)

    def mark_whole(self, operation: str) -> None:
        if not self._paused and self.whole_read is None:
            self.whole_read = operation

    @contextmanager
    def paused(self) -> Iterator[None]:
        """Accesses made by the session itself, not by the program."""
        self._paused += 1
        try:
            yield
        finally:
            self._paused -= 1

    # -- report ------------------------------------------------------------
    def report(self) -> Dict[str, Any]:
        namespaces = self.namespaces
        if self.whole_read is not None:
            read = set(namespaces)
        else:
            read = (self.read | ALWAYS_READ) & namespaces
        return {
            "schema": SCHEMA,
            "files": dict(sorted(self.files.items())),
            "read": sorted(read),
            "whole_read": self.whole_read,
            "loaded_elsewhere": sorted(self.loaded_elsewhere & set(self.files)),
            "unread_files": sorted(
                p
                for p, ns in self.files.items()
                if ns not in read and p not in self.loaded_elsewhere
            ),
        }


class TrackedConfig(DotDict):
    """``CONFIG`` that tells its :class:`ConfigAccess` what the program read.

    Behaves exactly like :class:`scitex_dict.DotDict`; see the module
    docstring for which operations count as reading one namespace and which
    count as reading all of them.
    """

    def __init__(self, dictionary: Any, access: ConfigAccess) -> None:
        object.__setattr__(self, "_access", access)
        with access.paused():
            super().__init__(dictionary)

    def __getattribute__(self, name: str) -> Any:
        if name in _STORAGE_ATTRS:
            caller = sys._getframe(1).f_code.co_filename
            if os.path.normcase(os.path.abspath(caller)) not in _INTERNAL_FILES:
                object.__getattribute__(self, "_access").mark_whole(name)
        return object.__getattribute__(self, name)

    # -- one namespace -------------------------------------------------------
    def __getattr__(self, key):
        if not key.startswith("_"):
            self._access.mark(key)
        return super().__getattr__(key)

    def __setattr__(self, key, value):
        if not key.startswith("_"):
            self._access.mark(key)
        super().__setattr__(key, value)

    def __delattr__(self, key):
        if not key.startswith("_"):
            self._access.mark(key)
        super().__delattr__(key)

    def __getitem__(self, key):
        self._access.mark(key)
        return super().__getitem__(key)

    def __setitem__(self, key, value):
        self._access.mark(key)
        super().__setitem__(key, value)

    def __delitem__(self, key):
        self._access.mark(key)
        super().__delitem__(key)

    def get(self, key, default=None):
        self._access.mark(key)
        return super().get(key, default)

    def __contains__(self, key):
        self._access.mark(key)
        return super().__contains__(key)

    def pop(self, key, *args):
        self._access.mark(key)
        return super().pop(key, *args)

    def setdefault(self, key, default=None):
        self._access.mark(key)
        return super().setdefault(key, default)

    # -- the whole mapping ---------------------------------------------------
    def keys(self):
        self._access.mark_whole("keys")
        return super().keys()

    def values(self):
        self._access.mark_whole("values")
        return super().values()

    def items(self):
        self._access.mark_whole("items")
        return super().items()

    def __iter__(self):
        self._access.mark_whole("iteration")
        return super().__iter__()

    def __len__(self):
        self._access.mark_whole("len")
        return super().__len__()

    def __bool__(self):
        self._access.mark_whole("truth value")
        return super().__bool__()

    def to_dict(self, include_private=False):
        self._access.mark_whole("to_dict")
        return super().to_dict(include_private=include_private)

    def copy(self):
        self._access.mark_whole("copy")
        return super().copy()

    def __str__(self):
        self._access.mark_whole("str")
        return super().__str__()

    def __repr__(self):
        self._access.mark_whole("repr")
        return super().__repr__()

    def _repr_pretty_(self, p, cycle):
        self._access.mark_whole("pretty print")
        return super()._repr_pretty_(p, cycle)

    def pformat(self, *args, **kwargs):
        self._access.mark_whole("pformat")
        return super().pformat(*args, **kwargs)

    def __eq__(self, other):
        self._access.mark_whole("comparison")
        return super().__eq__(other)

    def __ne__(self, other):
        self._access.mark_whole("comparison")
        return super().__ne__(other)

    def __lt__(self, other):
        self._access.mark_whole("comparison")
        return super().__lt__(other)

    def __gt__(self, other):
        self._access.mark_whole("comparison")
        return super().__gt__(other)

    __hash__ = None  # mutable mapping, as DotDict (which defines __eq__)

    def __dir__(self):
        self._access.mark_whole("dir")
        return super().__dir__()

    def __reduce_ex__(self, protocol):
        # A copy or pickle is a plain DotDict: it is the program's own data
        # from here on, and the recorder (holding a lock) does not travel.
        self._access.mark_whole("pickle/copy")
        return (DotDict, (dict(self._data),))


# ---------------------------------------------------------------------------
# Per-run registry and the scitex-io hook
# ---------------------------------------------------------------------------

_OPEN: Dict[str, ConfigAccess] = {}
_hook_registered = False


def _on_io_load(path: Path, result: Any, info: Optional[dict] = None) -> None:
    """scitex-io post-load hook: route every load to the open recorders."""
    info = info or {}
    realpath = str(info.get("realpath") or path)
    requested = str(info.get("requested") or path)
    for access in list(_OPEN.values()):
        access.note_load(realpath, requested)


def _ensure_hook() -> None:
    global _hook_registered
    if _hook_registered:
        return
    from scitex_io import register_post_load_hook

    register_post_load_hook(_on_io_load)
    _hook_registered = True


def begin_config_access(session_id: str) -> ConfigAccess:
    """Open run ``session_id``'s recorder (call before loading configs)."""
    _ensure_hook()
    access = ConfigAccess(session_id)
    _OPEN[str(session_id)] = access
    return access


def config_access(session_id: Optional[str]) -> Optional[ConfigAccess]:
    """The open recorder of run ``session_id`` (None when there is none)."""
    return _OPEN.get(str(session_id)) if session_id else None


def finish_config_access(session_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """Close run ``session_id``'s recorder and return its report.

    ``{"schema", "files": {realpath: namespace}, "read", "whole_read",
    "loaded_elsewhere", "unread_files"}``, or None when no recorder was open.
    """
    access = _OPEN.pop(str(session_id), None) if session_id else None
    return access.report() if access is not None else None


# EOF
