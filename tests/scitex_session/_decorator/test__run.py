#!/usr/bin/env python3
# File: ./tests/scitex_session/_decorator/test__run.py

"""``@session`` CLI run path (:mod:`scitex_session._decorator._run`).

Start-up cost guard, robust on CI (no wall-clock): a do-nothing ``@session``
script took ~6 s (paper-scitex-clew E5) because start-up imported heavy
libraries it never used (pandas/xarray via ``scitex_str``, the ``--help``
epilog built every run, lazy modules executed by the environment capture)
and fired moved-module deprecation warnings into every run log. Each check
runs the script in a fresh interpreter. Real subprocess — no mocks.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

#: Libraries a do-nothing session has no reason to import; each was imported
#: by session start-up before.
_HEAVY = frozenset(
    {"pandas", "xarray", "pyarrow", "scipy", "playwright", "docx", "torch"}
)

_TRIVIAL = textwrap.dedent(
    """
    import json, sys, warnings
    from pathlib import Path

    REPORT = Path(__file__).with_suffix(".json")
    # Session cost only: no provenance observer, so no store is needed.
    sys.modules["scitex_clew"] = None
    warnings.simplefilter("always", DeprecationWarning)
    _caught = []
    warnings.showwarning = lambda m, c, *a, **k: _caught.append(str(m))

    import scitex_session

    @scitex_session.session(verbose=False)
    def main(CONFIG=scitex_session.INJECTED):
        return 0

    if __name__ == "__main__":
        main()
        REPORT.write_text(json.dumps({
            "modules": sorted(sys.modules),
            "deprecations": [w for w in _caught if "has moved to" in w],
        }))
    """
)


def _run_trivial_session(root: Path) -> dict:
    """Run a do-nothing ``@session`` script in a fresh interpreter."""
    (root / "pyproject.toml").write_text("[project]\nname = 't'\n")
    script = root / "trivial.py"
    script.write_text(_TRIVIAL)
    keep = ("PATH", "HOME", "LANG", "SYSTEMROOT", "COVERAGE_PROCESS_START")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env["MPLBACKEND"] = "Agg"
    proc = subprocess.run(
        [sys.executable, str(script)],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert proc.returncode == 0, proc.stderr[-3000:]
    return json.loads(script.with_suffix(".json").read_text())


def test_trivial_session_imports_no_heavy_library(tmp_path):
    # Arrange
    report = _run_trivial_session(tmp_path)
    # Act
    imported = {m.split(".", 1)[0] for m in report["modules"]}
    # Assert
    assert sorted(imported & _HEAVY) == []


def test_trivial_session_triggers_no_moved_module_deprecation(tmp_path):
    # Arrange
    report = _run_trivial_session(tmp_path)
    # Act
    deprecations = report["deprecations"]
    # Assert
    assert deprecations == []


_NONE_DEFAULTS = textwrap.dedent(
    """
    import json, sys
    from pathlib import Path

    sys.modules["scitex_clew"] = None  # no store is needed

    import scitex_session

    @scitex_session.session(verbose=False)
    def main(CONFIG=None, plt=None, COLORS=None, rngg=None, logger=None, title=None):
        got = dict(CONFIG=CONFIG, plt=plt, COLORS=COLORS, rngg=rngg, logger=logger, title=title)
        Path(__file__).with_suffix(".json").write_text(
            json.dumps({k: v if isinstance(v, str) else type(v).__name__ for k, v in got.items()})
        )
        return 0

    if __name__ == "__main__":
        main()
    """
)


def _received(root: Path, *args: str) -> dict:
    """What ``main`` got for each parameter: its type, or the text itself."""
    (root / "pyproject.toml").write_text("[project]\nname = 't'\n")
    script = root / "defaults.py"
    script.write_text(_NONE_DEFAULTS)
    keep = ("PATH", "HOME", "LANG", "SYSTEMROOT", "COVERAGE_PROCESS_START")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env["MPLBACKEND"] = "Agg"
    proc = subprocess.run(
        [sys.executable, str(script), *args],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert proc.returncode == 0, proc.stderr[-3000:]
    return json.loads(script.with_suffix(".json").read_text())


def test_session_objects_replace_none_defaults(tmp_path):
    # Arrange
    names = ("CONFIG", "plt", "COLORS", "rngg", "logger")
    # Act
    got = _received(tmp_path)
    # Assert
    assert [name for name in names if got[name] == "NoneType"] == []


def test_none_default_of_the_users_own_parameter_stays_none(tmp_path):
    # Arrange
    name = "title"
    # Act
    got = _received(tmp_path)
    # Assert
    assert got[name] == "NoneType"


def test_value_from_the_command_line_wins_over_the_session_object(tmp_path):
    # Arrange
    given = "mine"
    # Act
    got = _received(tmp_path, "--logger", given)
    # Assert
    assert got["logger"] == given


def _exit_code(root: Path, body: str, ending: str = "main()") -> tuple:
    """``(exit code, folder of the run, output)`` of a script in a fresh interpreter."""
    script = root / "job.py"
    script.write_text(
        "import scitex_session\n\n"
        "@scitex_session.session\ndef main():\n    " + body + "\n\n"
        'if __name__ == "__main__":\n    ' + ending + "\n"
    )
    proc = subprocess.run(
        [sys.executable, str(script)], cwd=root, capture_output=True, text=True, timeout=120
    )
    ended = [p.parent.name for p in (root / "job_out").glob("FINISHED*/*")]
    return proc.returncode, ended, proc.stdout


@pytest.mark.parametrize(
    ("body", "code", "folder"),
    [
        ("return 1", 1, "FINISHED_ERROR"),
        ("return 0", 0, "FINISHED_SUCCESS"),
        ("return True", 0, "FINISHED_SUCCESS"),
        ("return {'n': 3}", 0, "FINISHED_SUCCESS"),
    ],
)
def test_the_process_ends_as_the_run_is_recorded(tmp_path, body, code, folder):
    # Arrange
    # Act
    returned, ended, _output = _exit_code(tmp_path, body)
    # Assert
    assert (returned, ended) == (code, [folder])


def test_a_call_from_another_function_gets_the_returned_value(tmp_path):
    # Arrange
    ending = "(lambda: print('got', main()))()"
    # Act
    returned, _ended, output = _exit_code(tmp_path, "return 1", ending)
    # Assert
    assert (returned, "got 1" in output) == (0, True)
