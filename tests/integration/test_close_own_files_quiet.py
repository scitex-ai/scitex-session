"""A session's own CONFIGS/ files are no lost provenance: a clean run counts none.

A real script in a real interpreter: the files are saved while the session closes.
"""

import os
import subprocess
import sys

SCRIPT = """
import scitex_io
import scitex_session as sess

# scitex-io counts a save outside every scope only when somebody listens.
scitex_io.register_post_save_hook(lambda *args, **kwargs: None)


@sess.session
def main():
    return 0


if __name__ == "__main__":
    main()
    print("UNSCOPED SAVES", scitex_io.observer_failures()["unscoped_saves"])
"""


def _run(tmp_path):
    script = tmp_path / "scripts" / "quiet.py"
    script.parent.mkdir()
    script.write_text(SCRIPT)
    env = {**os.environ, "SCITEX_CLEW_CAPTURE": "0", "MPLBACKEND": "agg"}
    return subprocess.run(
        [sys.executable, str(script)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )


def test_saving_the_session_configuration_is_no_unscoped_save(tmp_path):
    # Arrange
    expected = "UNSCOPED SAVES 0"
    # Act
    done = _run(tmp_path)
    # Assert
    assert expected in done.stdout, done.stdout + done.stderr


def test_the_session_configuration_is_still_saved(tmp_path):
    # Arrange
    _run(tmp_path)
    # Act
    saved = list(tmp_path.glob("scripts/quiet_out/FINISHED_SUCCESS/*/CONFIGS/CONFIG.pkl"))
    # Assert
    assert len(saved) == 1
