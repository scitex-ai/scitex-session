"""``STX-S011``: a ``@stx.session`` function that its file never calls.

Running such a file does nothing: no output, no record, exit code 0. The
engine's ``STX-S002`` asks for a ``__main__`` guard, but only outside the
library directories, and ``scripts/`` counts as one by default, although that
is where research scripts live. This rule asks the narrower question that holds
in every place: is there a session function whose name nothing in the file uses?

A warning, not an error: another file may import the function and call it.
"""

from __future__ import annotations

import ast
from pathlib import Path

from ._session_names import is_session_decorated, session_names

__all__ = ["S011_SPEC", "bind_never_called_checker"]

S011_SPEC = dict(
    id="STX-S011",
    severity="warning",
    category="structure",
    message=(
        "@stx.session function is never called in this file — running the file "
        "does nothing: no output, no record, exit code 0"
    ),
    suggestion=(
        "Call it at the end of the script:\n"
        "  if __name__ == '__main__':\n"
        "      main()\n"
        "If another file imports and calls it, keep it with "
        "`# stx-allow: STX-S011` on the `def` line."
    ),
    requires="",
)


def _has_main_guard(tree) -> bool:
    return any(
        isinstance(node, ast.If)
        and any(
            isinstance(part, ast.Name) and part.id == "__name__"
            for part in ast.walk(node.test)
        )
        for node in tree.body
    )


def _used_names(tree) -> set:
    """Names read anywhere, and names exported through a string (``__all__``)."""
    used = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            used.add(node.id)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            used.add(node.value)
    return used


def bind_never_called_checker(S011, spi):
    """Return the checker class emitting S011."""

    class SessionNeverCalledChecker(ast.NodeVisitor):
        accepts_filepath = True
        category = "structure"
        # Package-availability map for the ``requires`` gate; None = detect.
        available = None

        def __init__(self, source_lines, config, filepath="<stdin>"):
            self.source_lines = source_lines
            self.config = config
            self.filepath = filepath
            self.issues = []

        def visit_Module(self, tree):
            if "src" in Path(self.filepath).parts or spi.is_test_file(self.filepath):
                return
            if spi.is_script(self.filepath, self.config) and not _has_main_guard(tree):
                return  # STX-S002 already says it
            used = _used_names(tree)
            names = session_names(tree)
            for node in tree.body:
                if (
                    isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and is_session_decorated(node, names)
                    and node.name not in used
                ):
                    spi.add_issue(
                        self.issues,
                        S011,
                        node.lineno,
                        node.col_offset,
                        self.source_lines[node.lineno - 1].rstrip(),
                        self.config,
                        available=self.available,
                    )

    return SessionNeverCalledChecker


# EOF
