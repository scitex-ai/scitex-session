#!/usr/bin/env python3
# File: ./src/scitex_session/_lifecycle/_io_scope.py
"""The session's scitex-io provenance scope.

scitex-io tags every load/save hook payload with ``in_scope`` and tallies lost
provenance events (a raising observer hook, a failed sidecar scan, a missing
output) per *provenance scope*. A session is exactly such a recording window,
so it opens one at start and closes it at close; the run's tally is reported
in the close metadata as ``io_provenance``. Without it, every load/save inside
a session was logged as "outside any provenance scope".
"""

from __future__ import annotations

from typing import Any, Dict, Optional

_SCOPES: Dict[str, Any] = {}


def open_io_scope(session_id: str) -> None:
    """Enter ``scitex_io.provenance_scope(session_id)`` for the run's life."""
    from scitex_io import provenance_scope

    scope = provenance_scope(session_id)
    scope.__enter__()
    _SCOPES[session_id] = scope


def io_scope_failures(session_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """The run's failure tally so far; the scope stays open (None if none open).

    The session still saves its own ``CONFIGS/`` files after the tally went
    into the close metadata; ending the scope first made scitex-io warn about
    them in every run.
    """
    scope = _SCOPES.get(str(session_id)) if session_id else None
    return None if scope is None else scope.failures()


def close_io_scope(session_id: Optional[str]) -> None:
    """Leave the run's scope, if one is open."""
    scope = _SCOPES.pop(str(session_id), None) if session_id else None
    if scope is not None:
        scope.__exit__(None, None, None)


# EOF
