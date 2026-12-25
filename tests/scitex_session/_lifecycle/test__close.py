#!/usr/bin/env python3
# File: ./tests/scitex_session/_lifecycle/test__close.py

"""A folder of the project may be called ``RUNNING`` or ``LONG_RUNNING``.

Only the run directory's own ``RUNNING`` (the last one in the path) is
renamed when the run ends, and ``SDIR_OUT`` is the folder just above it.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from scitex_session._lifecycle._close import finished_run_dir

_SCRIPT = """
import sys

sys.modules["scitex_clew"] = None
import scitex_session as stx

@stx.session
def main(CONFIG=stx.INJECTED):
    (CONFIG.SDIR_RUN / "res.txt").write_text(str(CONFIG.SDIR_OUT))

main()
"""


@pytest.mark.parametrize(
    "running, finished",
    [
        ("/p/b_out/RUNNING/ID/", "/p/b_out/FINISHED_SUCCESS/ID/"),
        ("/p/b_out/RUNNING/ID", "/p/b_out/FINISHED_SUCCESS/ID/"),
        ("/LONG_RUNNING/b_out/RUNNING/ID/", "/LONG_RUNNING/b_out/FINISHED_SUCCESS/ID/"),
        ("/RUNNING/p/b_out/RUNNING/ID/", "/RUNNING/p/b_out/FINISHED_SUCCESS/ID/"),
        ("/LONG_RUNNING/b_out/ID/", "/LONG_RUNNING/b_out/ID/"),
    ],
)
def test_only_the_last_running_folder_is_renamed(running, finished):
    # Arrange
    status = 0
    # Act
    got = finished_run_dir(running, status)
    # Assert
    assert got == finished


@pytest.mark.parametrize("folder", ["LONG_RUNNING", "RUNNING/proj"])
def test_finished_run_stays_beside_its_script(tmp_path, folder):
    # Arrange
    project = tmp_path / folder
    project.mkdir(parents=True)
    (project / "pyproject.toml").write_text("[project]\nname = 't'\n")
    (project / "b.py").write_text(_SCRIPT)
    # Act
    subprocess.run(
        [sys.executable, str(project / "b.py")],
        cwd=project,
        env={**os.environ, "MPLBACKEND": "Agg"},
        capture_output=True,
        timeout=600,
    )
    found = [
        (p.parents[2], p.parent.parent.name, p.read_text())
        for p in tmp_path.rglob("res.txt")
    ]
    # Assert
    assert found == [(project / "b_out", "FINISHED_SUCCESS", str(project / "b_out"))]


# EOF
