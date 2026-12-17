#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A session start must not sync the whole host's filesystems.

``start()`` used to call ``scitex_io.flush(sys)``, which ends in
``os.sync()``: a write-back of every dirty page on the machine, not just
this run's files. On a busy shared host (CI runners, a multi-user server)
that call blocked a three-second script for more than three minutes.

The test runs a real ``@session`` script in a fresh interpreter and records,
with ``sys.setprofile``, every call to the ``posix`` sync functions made
while it runs. No mocks: the real decorator, the real start and close.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import scitex_session

SCRIPT = textwrap.dedent(
    """
    import atexit
    import os
    import sys

    CALLS = []


    def _hook(frame, event, arg):
        if event == "c_call" and getattr(arg, "__module__", None) == "posix":
            if arg.__name__ in ("sync", "syncfs"):
                CALLS.append(arg.__name__)


    def _report():
        sys.setprofile(None)
        with open(os.environ["SYNC_CALLS_REPORT"], "w") as fh:
            fh.write("\\n".join(CALLS))


    atexit.register(_report)
    sys.setprofile(_hook)

    import scitex_session as sess


    @sess.session
    def main(CONFIG=sess.INJECTED, logger=sess.INJECTED):
        return 0


    if __name__ == "__main__":
        main()
    """
)


def test_session_run_does_not_sync_the_host(tmp_path):
    # Arrange
    script = tmp_path / "tiny_session.py"
    script.write_text(SCRIPT)
    report = tmp_path / "sync_calls.txt"
    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(tmp_path),
        "MPLBACKEND": "Agg",
        "SCITEX_CLEW_CAPTURE": "0",
        # The child imports the scitex_session under test (this checkout),
        # not the tests/scitex_session package that sys.path would shadow it with.
        "PYTHONPATH": str(Path(scitex_session.__file__).resolve().parents[1]),
        "SYNC_CALLS_REPORT": str(report),
    }

    # Act
    done = subprocess.run(
        [sys.executable, str(script)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )

    # Assert
    assert (done.returncode, report.read_text().split()) == (0, []), (
        done.stdout[-2_000:] + done.stderr[-2_000:]
    )
