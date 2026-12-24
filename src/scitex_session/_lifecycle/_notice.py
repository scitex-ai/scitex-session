#!/usr/bin/env python3
"""The notice at the end of a session, asked for with ``notify=True``.

scitex-notification sends it; the package is optional. It goes to the one
backend the user has set, never along scitex-notification's fallback chain:
on a machine without a display that chain ends at a window nobody sees and
still reports success.
"""

from __future__ import annotations

import os
import threading
from typing import Optional

#: The setting of scitex-notification that names the user's backend.
BACKEND_ENV = "SCITEX_NOTIFICATION_DEFAULT_BACKEND"

#: Longest wait for a backend, in seconds: a mail server that does not answer
#: must not hold the end of a session.
TIMEOUT = 60

_INSTALL = (
    "the package scitex-notification is missing. "
    "Install it (Python 3.10 or later): pip install 'scitex-session[notify]'"
)
_NO_BACKEND = (
    f"no backend is set. Set {BACKEND_ENV} to the one to use, "
    "for example email, desktop, audio or webhook"
)


def send_notice(
    message: str,
    title: str = "SciTeX session",
    level: str = "info",
    timeout: float = TIMEOUT,
) -> Optional[str]:
    """Send one notice; return ``None``, or why it was not sent and the repair.

    Never raises: a notice must not fail the session it is about.
    """
    problems = ["no answer within %g s from the notification backend" % timeout]

    def _send() -> None:
        try:
            problems.append(_alert(message, title, level))
        except Exception as e:  # noqa: BLE001 - returned to the caller
            problems.append(str(e) or type(e).__name__)

    # A thread of its own: ``alert`` cannot report a failure from inside a
    # running event loop (a notebook), and the wait must have an end.
    worker = threading.Thread(target=_send, name="scitex-session-notice", daemon=True)
    worker.start()
    worker.join(timeout)
    return problems[-1]


def _alert(message: str, title: str, level: str) -> Optional[str]:
    try:
        import scitex_notification
    except ModuleNotFoundError as e:
        if e.name in (None, "scitex_notification"):
            return _INSTALL
        raise
    # Read after the import, which loads the user's notification settings.
    backend = os.environ.get(BACKEND_ENV)
    if not backend:
        return _NO_BACKEND
    try:
        sent = scitex_notification.alert(
            message, title=title, backend=backend, level=level
        )
    except Exception as e:  # noqa: BLE001 - every backend raises its own
        return f"{e} See: scitex-notification list-backends"
    return None if sent else f"the backend {backend!r} did not deliver it"


# EOF
