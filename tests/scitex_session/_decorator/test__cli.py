#!/usr/bin/env python3
# File: ./tests/scitex_session/_decorator/test__cli.py

"""An option on the command line gives the function the value that was typed.

``--normalize`` of a parameter ``normalize: bool = True`` switched it off, and
``--zscore False`` of a parameter ``zscore=False`` arrived as the text
``"False"``, which counts as true.
"""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from scitex_session._decorator._cli import _create_parser


def _annotated(normalize: bool = True, zscore: bool = False):
    """Two switches with an annotation."""


def _plain(
    on=True, off=False, alpha=0.05, count=3, name="x", where=Path("a"), rest=None
):
    """No parameter has an annotation."""


def _rival(plot: bool = True, no_plot: bool = False):
    """The negated name of the first switch is the name of the second."""


def _items(channels=(1, 2)):
    """A default that is no single value."""


def _parse(func, *argv):
    return vars(_create_parser(func).parse_args(list(argv)))


@pytest.mark.parametrize(
    "argv, name, value",
    [
        ([], "normalize", True),
        (["--normalize"], "normalize", True),
        (["-n"], "normalize", True),
        (["--no-normalize"], "normalize", False),
        (["--normalize", "false"], "normalize", False),
        ([], "zscore", False),
        (["--zscore"], "zscore", True),
        (["--no-zscore"], "zscore", False),
    ],
)
def test_annotated_switch_has_the_typed_value(argv, name, value):
    # Arrange
    func = _annotated
    # Act
    got = _parse(func, *argv)[name]
    # Assert
    assert got is value


@pytest.mark.parametrize(
    "argv, name, value",
    [
        (["--off", "False"], "off", False),
        (["--off", "true"], "off", True),
        (["--on", "False"], "on", False),
        (["--on=TRUE"], "on", True),
        (["--off"], "off", True),
        (["--no-on"], "on", False),
        (["--alpha", "0.01"], "alpha", 0.01),
        (["--count", "7"], "count", 7),
        (["--name", "7"], "name", "7"),
        (["--where", "b"], "where", Path("b")),
        (["--rest", "7"], "rest", "7"),
        ([], "rest", None),
    ],
)
def test_parameter_without_annotation_takes_the_type_of_its_default(argv, name, value):
    # Arrange
    func = _plain
    # Act
    got = _parse(func, *argv)[name]
    # Assert
    assert (type(got), got) == (type(value), value)


def test_default_that_is_no_single_value_leaves_the_text_whole():
    # Arrange
    func = _items
    # Act
    got = _parse(func, "--channels", "3,4")["channels"]
    # Assert
    assert got == "3,4"


@pytest.mark.parametrize(
    "func, argv, sentence",
    [
        (_plain, ["--off", "nope"], "write true or false, not 'nope'"),
        (_annotated, ["--zscore", "0"], "write true or false, not '0'"),
        (_annotated, ["--no-zscore", "false"], "--no-zscore takes no value"),
        (_plain, ["--count", "2.5"], "invalid int value: '2.5'"),
    ],
)
def test_value_that_does_not_fit_is_refused_with_a_sentence(
    func, argv, sentence, capsys
):
    # Arrange
    parser = _create_parser(func)
    # Act
    with contextlib.suppress(SystemExit):
        parser.parse_args(argv)
    # Assert
    assert sentence in capsys.readouterr().err


@pytest.mark.parametrize(
    "func, argv, lines",
    [
        (
            _annotated,
            ["--normalize"],
            ["normalize = True (before 0.11.0 this option switched it off)"],
        ),
        (_annotated, ["--normalize", "true"], []),
        (_annotated, ["--no-normalize"], []),
        (_annotated, ["--zscore"], []),
        (_plain, ["--on"], []),
    ],
)
def test_option_that_changed_its_meaning_says_so(func, argv, lines, capsys):
    # Arrange
    parser = _create_parser(func)
    # Act
    parser.parse_args(argv)
    # Assert
    assert capsys.readouterr().err.splitlines() == lines


def test_negated_name_that_is_a_parameter_belongs_to_that_parameter():
    # Arrange
    func = _rival
    # Act
    got = _parse(func, "--no-plot")
    # Assert
    assert got == {"plot": True, "no_plot": True}


def test_script_gets_what_was_typed(tmp_path):
    # Arrange
    script = tmp_path / "e.py"
    script.write_text(
        textwrap.dedent(
            """
            import sys

            sys.modules["scitex_clew"] = None
            import scitex_session as stx

            @stx.session
            def main(normalize: bool = True, alpha=0.05, zscore=False, CONFIG=stx.INJECTED):
                print("GOT", normalize, repr(alpha), repr(zscore))

            main()
            """
        )
    )
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 't'\n")
    # Act
    out = subprocess.run(
        [sys.executable, str(script)]
        + ["--normalize", "--alpha", "0.01", "--zscore", "False"],
        cwd=tmp_path,
        env={**os.environ, "MPLBACKEND": "Agg"},
        capture_output=True,
        text=True,
        timeout=600,
    ).stdout
    # Assert
    assert "GOT True 0.01 False" in out.splitlines()


# EOF
