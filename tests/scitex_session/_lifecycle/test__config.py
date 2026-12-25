#!/usr/bin/env python3
# File: ./tests/scitex_session/_lifecycle/test__config.py

"""``SDIR_OUT`` is the folder just above the run directory's own ``RUNNING``."""

from __future__ import annotations

from pathlib import Path

import pytest

from scitex_session._lifecycle._config import derive_sdir_out


@pytest.mark.parametrize(
    "running, out",
    [
        ("/p/b_out/RUNNING/ID/", "/p/b_out"),
        ("/LONG_RUNNING/b_out/RUNNING/ID/", "/LONG_RUNNING/b_out"),
        ("/RUNNING/p/b_out/RUNNING/ID/", "/RUNNING/p/b_out"),
        ("/p/b_out/ID/", "/p/b_out"),
    ],
)
def test_output_folder_is_the_one_above_the_last_running_folder(running, out):
    # Arrange
    expected = Path(out)
    # Act
    got = derive_sdir_out(running)
    # Assert
    assert got == expected


# EOF
