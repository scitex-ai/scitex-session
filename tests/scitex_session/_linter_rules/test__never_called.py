"""Tests for scitex_session._linter_rules._never_called — STX-S011."""

import ast

import pytest
from scitex_dev.linter import spi
from scitex_dev.linter.config import LinterConfig

from scitex_session._linter_rules._never_called import S011_SPEC, bind_never_called_checker
from scitex_session._linter_plugin import _is_session_decorated, get_plugin


class _Checker(
    bind_never_called_checker(spi.Rule(**S011_SPEC), spi, _is_session_decorated)
):
    # The umbrella `scitex` (the rule's `requires`) may be absent here.
    available = {"scitex": True}


_MAIN = "import scitex as stx\n\n\n@stx.session\ndef main():\n    return 0\n"
_GUARD = "\n\nif __name__ == '__main__':\n"


def _lines(source, filepath="scripts/01_fit_model.py"):
    checker = _Checker(source.splitlines(), LinterConfig(), filepath=filepath)
    checker.visit(ast.parse(source))
    return [issue.line for issue in checker.issues]


def test_session_function_never_called_under_scripts_is_reported():
    # Arrange
    source = _MAIN
    # Act
    found = _lines(source)
    # Assert
    assert found == [5]


def test_guard_that_calls_something_else_is_reported():
    # Arrange
    source = _MAIN + _GUARD + "    print('done')\n"
    # Act
    found = _lines(source)
    # Assert
    assert found == [5]


@pytest.mark.parametrize(
    "ending",
    [
        _GUARD + "    main()\n",
        "\n\nmain()\n",
        "\n\n__all__ = ['main']\n",
    ],
)
def test_called_or_exported_function_is_not_reported(ending):
    # Arrange
    source = _MAIN + ending
    # Act
    found = _lines(source)
    # Assert
    assert found == []


@pytest.mark.parametrize(
    "filepath", ["src/pkg/_run.py", "tests/test_run.py", "run_analysis.py"]
)
def test_library_tests_and_files_covered_by_s002_are_not_reported(filepath):
    # Arrange
    source = _MAIN
    # Act
    found = _lines(source, filepath=filepath)
    # Assert
    assert found == []


def test_plugin_declares_the_rule():
    # Arrange
    plugin = get_plugin()
    # Act
    ids = [rule.id for rule in plugin["rules"]]
    # Assert
    assert ids.count("STX-S011") == 1
