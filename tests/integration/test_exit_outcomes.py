"""A run is recorded with the outcome it had, however it ended.

``sys.exit(7)`` and Ctrl-C used to leave a FINISHED_SUCCESS directory and to
tell the close hooks (e.g. scitex-clew) "success". Each case runs a real
script in a process of its own.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

SCRIPT = """
import sys
import scitex_session as sess

def on_close(status, exit_code):
    with open("hook.txt", "a") as f:
        f.write(f"{status} {exit_code}")

sess.register_session_close_hook(on_close)

def body():
    %(body)s

if %(imperative)r:
    sess._run(body, verbose=False, agg=True)
else:
    @sess.session(verbose=False, agg=True, sdir_suffix="")
    def main():
        return body()

    main()
"""

OUTCOMES = [
    ("sys.exit(7)", 7, "FINISHED_ERROR", "failed 7"),
    ("sys.exit('bad input')", 1, "FINISHED_ERROR", "failed 1"),
    ("sys.exit()", 0, "FINISHED_SUCCESS", "success 0"),
    ("raise KeyboardInterrupt", 130, "FINISHED_ERROR", "failed 130"),
    ("raise ValueError('x')", 1, "FINISHED_ERROR", "failed 1"),
    ("return None", 0, "FINISHED_SUCCESS", "success 0"),
]

CASES = [(*case, how) for how in (False, True) for case in OUTCOMES] + [
    ("return 2", 2, "FINISHED_ERROR", "failed 2", False),
    # run() hands the value to its caller, who decides what the process says.
    ("return 2", 0, "FINISHED_ERROR", "failed 2", True),
]


def _run(tmp_path, body, imperative=False):
    script = tmp_path / "script.py"
    script.write_text(SCRIPT % {"body": body, "imperative": imperative})
    done = subprocess.run(
        [sys.executable, str(script)], cwd=tmp_path, capture_output=True, text=True
    )
    # A process stopped by Ctrl-C reports the signal (-2), shells show 130.
    code = {-2: 130}.get(done.returncode, done.returncode)
    states = [p.name for p in (tmp_path / "script_out").glob("*") if any(p.iterdir())]
    return code, states, (tmp_path / "hook.txt").read_text()


@pytest.mark.parametrize("body, code, state, hook, imperative", CASES)
def test_the_record_has_the_outcome_of_the_run(
    tmp_path, body, code, state, hook, imperative
):
    # Arrange
    expected = (code, [state], hook)
    # Act
    outcome = _run(tmp_path, body, imperative)
    # Assert
    assert outcome == expected


BLOCKED = (
    "import os; from pathlib import Path; from scitex_session._manager import "
    "get_global_session_manager as m; "
    "run = Path(next(iter(m().active_sessions.values()))['config']['SDIR_RUN']); "
    "(run / 'd').mkdir(); "
    "done = Path(str(run).replace('RUNNING', '%s')); "
    "(done / 'd').mkdir(parents=True); %s"
)


@pytest.mark.parametrize(
    "state, end, code, hook",
    [
        ("FINISHED_SUCCESS", "None", 1, "failed 1"),
        ("FINISHED_ERROR", "sys.exit(7)", 7, "failed 7"),
    ],
    ids=["after a return", "after an exit"],
)
def test_a_run_directory_that_cannot_be_moved_is_an_error(
    tmp_path, state, end, code, hook
):
    # Arrange: a file tree of an earlier run is in the way
    body = BLOCKED % (state, end)
    # Act
    outcome = _run(tmp_path, body)
    # Assert
    assert (outcome[0], "RUNNING" in outcome[1], outcome[2]) == (code, True, hook)
