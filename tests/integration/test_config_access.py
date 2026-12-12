#!/usr/bin/env python3
# File: ./tests/integration/test_config_access.py
"""End to end: a real ``@session`` script reports which config files it read.

A throw-away project holds ``config/PARAMS.yaml`` (read by the script) and
``config/UNUSED.yaml`` (never named). The script runs in a subprocess; the
run's ``CONFIGS/CONFIG.yaml`` carries the ``config_access`` report in
``_PROVENANCE`` (the same dict the session-close hooks receive). No mocks.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
import scitex_io

SCRIPT = textwrap.dedent(
    """
    import scitex_io as sio
    import scitex_session


    @scitex_session.session(verbose=False)
    def main(mode: str = "plain", CONFIG=scitex_session.INJECTED):
        threshold = CONFIG.PARAMS.THRESHOLD
        if mode == "iterate":
            names = sorted(CONFIG)
        if mode == "load-unused":
            sio.load("config/UNUSED.yaml")
        sio.save({"threshold": threshold}, "out.json")
        return 0


    if __name__ == "__main__":
        main()
    """
)


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "proj"
    (root / "config").mkdir(parents=True)
    (root / "scripts").mkdir()
    (root / "config" / "PARAMS.yaml").write_text("THRESHOLD: 0.5\n")
    (root / "config" / "UNUSED.yaml").write_text("COLOUR: red\n")
    (root / "scripts" / "run.py").write_text(SCRIPT)
    return root


def _access_report(project: Path, *flags: str) -> dict:
    env = {**os.environ, "SCITEX_CLEW_CAPTURE": "0"}
    result = subprocess.run(
        [sys.executable, "scripts/run.py", *flags],
        cwd=project,
        capture_output=True,
        text=True,
        timeout=300,
        env=env,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    (cfg,) = (project / "scripts" / "run_out" / "FINISHED_SUCCESS").glob(
        "*/CONFIGS/CONFIG.yaml"
    )
    return dict(scitex_io.load(str(cfg)))["_PROVENANCE"]["config_access"]


def _real(project: Path, name: str) -> str:
    return os.path.realpath(project / "config" / name)


def test_a_config_file_the_script_never_names_is_reported_unread(project):
    # Arrange
    flags = ()
    # Act
    report = _access_report(project, *flags)
    # Assert
    assert (report["read"], report["unread_files"]) == (
        ["PARAMS"],
        [_real(project, "UNUSED.yaml")],
    )


def test_iterating_config_reads_every_file(project):
    # Arrange
    flags = ("--mode", "iterate")
    # Act
    report = _access_report(project, *flags)
    # Assert
    assert (report["whole_read"], report["unread_files"]) == ("iteration", [])


def test_a_config_file_the_script_loads_itself_is_kept(project):
    # Arrange
    flags = ("--mode", "load-unused")
    # Act
    report = _access_report(project, *flags)
    # Assert
    assert (report["loaded_elsewhere"], report["unread_files"]) == (
        [_real(project, "UNUSED.yaml")],
        [],
    )


# EOF
