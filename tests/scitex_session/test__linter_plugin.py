"""Tests for scitex_session._linter_plugin — the @stx.session structure rules.

STX-S001/S003/S004/S006 moved here from the scitex-dev engine with the
same metadata, except `requires`: they also work without the umbrella `scitex`.
"""

import ast
from dataclasses import replace

import pytest
from scitex_dev.linter import spi
from scitex_dev.linter.config import LinterConfig

from scitex_session._linter_plugin import (
    S008_SPEC,
    _bind_checker,
    get_plugin,
    make_rules,
)

_IDS = ("STX-S001", "STX-S003", "STX-S004", "STX-S006")


class _Checker(_bind_checker(make_rules(spi.Rule), spi)):
    # The rules must work without the umbrella `scitex`.
    available = {"scitex": False}


def _findings(source, filepath="run_analysis.py", config=None):
    checker = _Checker(source.splitlines(), config or LinterConfig(), filepath=filepath)
    checker.visit(ast.parse(source))
    return [(i.rule.id, i.line) for i in checker.issues]


_FULL_SIGNATURE = (
    "CONFIG=stx.session.INJECTED, plt=stx.session.INJECTED, "
    "COLORS=stx.session.INJECTED, rngg=stx.session.INJECTED, "
    "logger=stx.session.INJECTED"
)


def test_plugin_rules_match_engine_compatibility_copy():
    # Arrange
    from scitex_dev.linter.rules import ALL_RULES

    # Act
    declared = {r.id: replace(r, requires="") for r in get_plugin()["rules"]}
    # Assert — delete together with the engine copy once the handover ends.
    assert {rid: declared[rid] for rid in (*_IDS, "STX-S008")} == {
        rid: replace(ALL_RULES[rid], requires="") for rid in (*_IDS, "STX-S008")
    }


def test_main_guard_without_session_decorator_reports_s001():
    # Arrange
    source = "def main():\n    return 0\n\nif __name__ == '__main__':\n    main()\n"
    # Act
    found = _findings(source)
    # Assert
    assert found == [("STX-S001", 1)]


@pytest.mark.parametrize(
    ("imported", "decorator"),
    [
        ("import scitex_session as sess", "sess.session"),
        ("import scitex_session", "scitex_session.session"),
        ("from scitex_session import session as tracked", "tracked"),
    ],
)
def test_directly_imported_session_satisfies_s001(imported, decorator):
    # Arrange
    source = (
        f"{imported}\n@{decorator}\ndef main({_FULL_SIGNATURE}):\n    return 0\n"
        "if __name__ == '__main__':\n    main()\n"
    )
    # Act
    found = _findings(source)
    # Assert
    assert found == []


def test_same_name_from_another_package_is_no_session():
    # Arrange
    source = (
        "import requests as sess\n@sess.session\ndef main():\n    return 0\n"
        "if __name__ == '__main__':\n    main()\n"
    )
    # Act
    found = _findings(source)
    # Assert
    assert found == [("STX-S001", 1)]


def test_module_decorator_satisfies_s001():
    # Arrange
    source = (
        "import scitex as stx\n@stx.module(name='m')\ndef main():\n    return 0\n"
        "if __name__ == '__main__':\n    main()\n"
    )
    # Act
    found = _findings(source)
    # Assert
    assert found == []


def test_argparse_in_script_reports_s003_per_statement():
    # Arrange
    source = "import argparse\nfrom argparse import ArgumentParser\n"
    # Act
    found = _findings(source)
    # Assert
    assert found == [("STX-S003", 1), ("STX-S003", 2)]


def test_argparse_in_library_code_is_not_reported():
    # Arrange
    source = "import argparse\n"
    # Act
    found = _findings(source, filepath="src/pkg/cli.py")
    # Assert
    assert found == []


def test_session_without_int_return_reports_s004():
    # Arrange
    source = f"import scitex as stx\n@stx.session\ndef main({_FULL_SIGNATURE}):\n    return None\n"
    # Act
    found = _findings(source, filepath="src/pkg/x.py")
    # Assert
    assert found == [("STX-S004", 3)]


def test_missing_injected_params_message_names_them():
    # Arrange
    source = (
        "import scitex as stx\n@stx.session\ndef main(CONFIG, plt):\n    return 0\n"
    )
    checker = _Checker(source.splitlines(), LinterConfig(), filepath="src/pkg/x.py")
    # Act
    checker.visit(ast.parse(source))
    # Assert
    assert checker.issues[0].rule.message == (
        "@stx.session function missing INJECTED parameters: COLORS, logger, rngg. "
        "All 5 must be declared: CONFIG, COLORS, logger, plt, rngg"
    )


def test_keyword_only_injected_params_count_as_declared():
    # Arrange
    source = (
        f"import scitex as stx\n@stx.session\nasync def main(*, {_FULL_SIGNATURE}):\n"
        "    return 0\n"
    )
    # Act
    found = _findings(source, filepath="src/pkg/x.py")
    # Assert
    assert found == []


def test_disabled_rule_is_not_reported():
    # Arrange
    config = LinterConfig(disable=["STX-S003"])
    # Act
    found = _findings("import argparse\n", config=config)
    # Assert
    assert found == []


class _S008Checker(
    _bind_checker(make_rules(spi.Rule), spi, s008=spi.Rule(**S008_SPEC))
):
    available = {"scitex": True}


def _s008(source, filepath="run_analysis.py"):
    checker = _S008Checker(source.splitlines(), LinterConfig(), filepath=filepath)
    checker.visit(ast.parse(source))
    return [
        (i.line, i.rule.message) for i in checker.issues if i.rule.id == "STX-S008"
    ]


def test_hard_coded_threshold_in_script_reports_s008():
    # Arrange
    source = "def main():\n    ALPHA = 0.05\n    return 0\n"
    # Act
    found = _s008(source)
    # Assert
    assert [line for line, _ in found] == [2]


def test_s008_skips_test_files():
    # Arrange
    source = "ALPHA = 0.05\n"
    # Act
    found = _s008(source, filepath="tests/test_x.py")
    # Assert
    assert found == []
