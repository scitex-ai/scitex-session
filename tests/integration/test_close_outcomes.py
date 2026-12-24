"""What a session records about its end when ``close`` itself is the question.

``close(CONFIG)`` without a status, a run directory that cannot be moved, an
error inside ``close``: the close hooks (e.g. scitex-clew), the session record
and the messages must tell the same story. Each case is a real script in a
process of its own.
"""

from __future__ import annotations

import contextlib
import json
import subprocess
import sys

import pytest

SCRIPT = """
import json, os, sys
from pathlib import Path
import matplotlib.pyplot as plt
import scitex_session as sess
from scitex_session._manager import get_global_session_manager

told = []

@sess.register_session_close_hook
def on_close(status, exit_code):
    told.append([status, exit_code])

def start():
    return sess._start(sys, plt, file=__file__, verbose=False, agg=True)[0]

def block(CONFIG, state):
    run = Path(CONFIG["SDIR_RUN"])
    (run / "d").mkdir()
    (Path(str(run).replace("RUNNING", state)) / "d").mkdir(parents=True)

try:
%s
except BaseException as error:
    told.append(type(error).__name__)
record = next(iter(get_global_session_manager().list_sessions().values()))
told.append([record["status"], record.get("exit_code")])
Path("told.json").write_text(json.dumps(told))
"""

PLAIN = """
    CONFIG = start()
    try:
        {body}
    finally:
        sess.close(CONFIG, verbose=False)
"""

IN_A_HANDLER = """
    try:
        raise LookupError("handled before the session")
    except LookupError:
        CONFIG = start()
        try:
            {body}
        finally:
            sess.close(CONFIG, verbose=False)
"""


def _told(tmp_path, body):
    script = tmp_path / "script.py"
    script.write_text(SCRIPT % body)
    subprocess.run([sys.executable, str(script)], cwd=tmp_path, capture_output=True)
    return json.loads((tmp_path / "told.json").read_text())


@pytest.mark.parametrize("pattern", [PLAIN, IN_A_HANDLER], ids=["plain", "in except"])
@pytest.mark.parametrize(
    "body, expected",
    [
        ("pass", [["success", 0], ["closed", 0]]),
        ("raise ValueError", [["failed", 1], "ValueError", ["closed", 1]]),
        ("sys.exit(7)", [["failed", 7], "SystemExit", ["closed", 7]]),
    ],
    ids=["ends well", "raises", "exits"],
)
def test_close_without_a_status_tells_how_the_run_ended(
    tmp_path, pattern, body, expected
):
    # Arrange
    script_body = pattern.format(body=body)
    # Act
    told = _told(tmp_path, script_body)
    # Assert
    assert told == expected


@pytest.mark.parametrize(
    "status, state, code", [(0, "FINISHED_SUCCESS", 1), (7, "FINISHED_ERROR", 7)]
)
def test_a_run_that_could_not_be_moved_is_recorded_as_failed(
    tmp_path, status, state, code
):
    # Arrange: an earlier run is in the way
    body = f"""
    CONFIG = start()
    block(CONFIG, {state!r})
    sess.close(CONFIG, verbose=False, exit_status={status})
"""
    # Act
    told = _told(tmp_path, body)
    # Assert
    assert told == [["failed", code], "FileExistsError", ["closed", code]]


def test_an_error_inside_close_is_recorded_as_failed(tmp_path):
    # Arrange: the run directory is unknown, so close stops before the hooks
    body = """
    CONFIG = start()
    del CONFIG["SDIR_RUN"]
    sess.close(CONFIG, verbose=False, exit_status=0)
"""
    # Act
    told = _told(tmp_path, body)
    # Assert
    assert told == [["failed", 1], "KeyError", ["closed", 1]]


def test_no_success_is_claimed_when_the_old_directory_stays(tmp_path, caplog):
    # Arrange: rmtree refuses a symbolic link, after everything was copied
    from scitex_session._lifecycle._close import running2finished

    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "FINISHED_SUCCESS" / "run").mkdir(parents=True)
    (tmp_path / "RUNNING").mkdir()
    run = tmp_path / "RUNNING" / "run"
    run.symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    caplog.set_level("INFO")
    # Act
    with contextlib.suppress(OSError):
        running2finished({"SDIR_RUN": str(run)}, exit_status=0)
    # Assert
    assert "Congratulations" not in caplog.text


# EOF
