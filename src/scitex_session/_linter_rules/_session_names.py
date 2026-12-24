"""Which names in a file mean this package's ``session`` decorator."""

from __future__ import annotations

import ast

__all__ = ["is_session_decorated", "session_names"]

# Namespaces recognised without looking at the imports.
_NAMESPACES = ("stx", "scitex", "scitex_io")


def session_names(tree) -> frozenset:
    """The decorator as the imports of ``tree`` name it.

    ``import scitex_session as sess`` gives ``sess.session``;
    ``from scitex_session import session as tracked`` gives ``tracked``.
    """
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(
                f"{alias.asname or alias.name}.session"
                for alias in node.names
                if alias.name == "scitex_session"
            )
        elif isinstance(node, ast.ImportFrom) and node.module == "scitex_session":
            names.update(
                alias.asname or alias.name
                for alias in node.names
                if alias.name == "session"
            )
    return frozenset(names)


def is_session_decorated(node, names=frozenset()) -> bool:
    """``@stx.session``, a bare ``@session``, or one of ``names``."""
    for deco in node.decorator_list:
        if (
            isinstance(deco, ast.Attribute)
            and isinstance(deco.value, ast.Name)
            and deco.attr == "session"
            and (deco.value.id in _NAMESPACES or f"{deco.value.id}.session" in names)
        ):
            return True
        if isinstance(deco, ast.Name) and (deco.id == "session" or deco.id in names):
            return True
    return False
