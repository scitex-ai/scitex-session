#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Timestamp: "2026-05-26 (ywatanabe)"
# File: src/scitex_session/_decorator/_cli.py
"""argparse generation from a function's signature.

Pulled out of the original ``_decorator.py`` (>512 lines) so each piece
of the @stx.session machinery lives in a focused module.
"""

from __future__ import annotations

import argparse
import inspect
import os
import sys
import types
from numbers import Number
from pathlib import Path, PurePath
from typing import (
    Any,
    Callable,
    Literal,
    Union,
    get_args,
    get_origin,
    get_type_hints,
)

from scitex_logging import getPlainConsole

from .. import INJECTED


def _true_or_false(text: str) -> bool:
    """The value of a switch that was written out: ``--zscore False``."""
    try:
        return {"true": True, "false": False}[text.lower()]
    except KeyError:
        raise argparse.ArgumentTypeError(f"write true or false, not {text!r}") from None


class _SwitchAction(argparse.Action):
    """``--name`` is True and ``--no-name`` is False, whatever the default.

    ``--name true`` and ``--name false`` are understood too.
    ``was_switched_off`` marks the switch that ``--name`` turned OFF before
    0.11.0 (an annotated parameter whose default is True): typing it says so.
    """

    def __init__(self, option_strings, dest, negation, was_switched_off, **kwargs):
        self._negation = negation
        self._was_switched_off = was_switched_off
        if negation:
            option_strings = [*option_strings, negation]
        super().__init__(
            option_strings,
            dest,
            nargs="?",
            type=_true_or_false,
            metavar="true|false",
            **kwargs,
        )

    def __call__(self, parser, namespace, values, option_string=None):
        if option_string is not None and option_string == self._negation:
            if values is not None:
                parser.error(f"{option_string} takes no value")
            values = False
        elif values is None:
            values = True
            if self._was_switched_off:
                getPlainConsole(__name__).emit(
                    f"{self.dest} = True (before 0.11.0 this option switched it off)",
                    stream=sys.stderr,
                )
        setattr(namespace, self.dest, values)


#: The types that hold several values. Called with a text, each of them takes
#: it apart: ``list("34")`` is ``["3", "4"]``.
_CONTAINERS = (list, tuple, set, frozenset)


def _reader_of_item(item) -> Callable[[str], Any]:
    """What reads one value of a ``list[item]`` from its text."""
    if item is Any:
        return str
    if item is bool:
        return _true_or_false
    if get_origin(item) is Literal:
        choices = {str(choice): choice for choice in get_args(item)}

        def one_of(text: str):
            if text not in choices:
                raise argparse.ArgumentTypeError(
                    f"write one of {', '.join(choices)}, not {text!r}"
                )
            return choices[text]

        return one_of
    if get_origin(item) is None and item not in _CONTAINERS and callable(item):
        return item

    def refuse(text: str):
        name = str(item) if get_origin(item) else getattr(item, "__name__", item)
        raise argparse.ArgumentTypeError(
            f"a value of {name} cannot be typed as an option"
        )

    return refuse


class _SeveralAction(argparse.Action):
    """``--name a b c`` for a parameter that is a list, tuple or set.

    Each value is read whole, as the type in the brackets: ``list[int]``.
    Without brackets it is text. ``tuple[int, str]`` takes exactly two values.
    """

    def __init__(self, option_strings, dest, annotation, **kwargs):
        self._container = get_origin(annotation) or annotation
        items = get_args(annotation) or (str,)
        self._readers = [_reader_of_item(i) for i in items if i is not Ellipsis]
        fixed = self._container is tuple and get_args(annotation)
        self._one_each = bool(fixed) and Ellipsis not in items
        super().__init__(
            option_strings,
            dest,
            nargs=len(items) if self._one_each else "+",
            **kwargs,
        )

    def __call__(self, parser, namespace, values, option_string=None):
        readers = self._readers if self._one_each else self._readers * len(values)
        read = [self._read(reader, text) for reader, text in zip(readers, values)]
        setattr(namespace, self.dest, self._container(read))

    def _read(self, reader, text):
        try:
            return reader(text)
        except argparse.ArgumentTypeError as error:
            raise argparse.ArgumentError(self, str(error)) from None
        except (TypeError, ValueError):
            name = getattr(reader, "__name__", reader)
            raise argparse.ArgumentError(
                self, f"invalid {name} value: {text!r}"
            ) from None


#: ``Optional[X]`` and, from Python 3.10 on, ``X | None``.
_UNIONS = (Union, getattr(types, "UnionType", Union))


def _without_none(annotation):
    """``X`` for ``Optional[X]`` and ``X | None``; anything else as it is.

    ``None`` cannot be typed: it is the default, for "option not given".
    """
    if get_origin(annotation) not in _UNIONS:
        return annotation
    others = [arg for arg in get_args(annotation) if arg is not type(None)]
    return others[0] if len(others) == 1 else annotation


def _type_of_default(default) -> type:
    """The type a parameter without annotation has: that of its default.

    A default that is no single value (``None``, a list, a dict, ...) does not
    say how to read a text, so the text is passed on as it was typed.
    """
    return type(default) if isinstance(default, (Number, PurePath)) else str


def _create_parser(func: Callable) -> argparse.ArgumentParser:
    """Create an ArgumentParser from ``func``'s signature.

    Parameters
    ----------
    func : callable
        Function to create the parser for. Its parameters become CLI
        arguments of the annotated type, or of the type of the default
        when there is no annotation; parameters with default value
        ``INJECTED`` are skipped (they're injected by the decorator).

    Returns
    -------
    argparse.ArgumentParser
        Parser configured with the function's args + an epilog that
        documents the decorator-injected globals.
    """
    sig = inspect.signature(func)
    doc = inspect.getdoc(func) or f"Run {func.__name__}"

    # Try to get type hints.
    try:
        type_hints = get_type_hints(func)
    except Exception:
        type_hints = {}

    parser = _LazyEpilogParser(
        epilog_factory=lambda: _build_epilog(func),
        description=doc,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    used_short_forms = {"h"}  # Reserve -h for help.

    for param_name, param in sig.parameters.items():
        # Skip parameters with INJECTED as default.
        if param.default != inspect.Parameter.empty and isinstance(
            param.default, type(INJECTED)
        ):
            continue

        short_form = _generate_short_form(param_name, used_short_forms)
        if short_form:
            used_short_forms.add(short_form)

        # `plot` and `no_plot` side by side: `--no-plot` is the second one.
        negation = None
        if f"no_{param_name}" not in sig.parameters:
            negation = f"--no-{param_name.replace('_', '-')}"

        _add_argument(parser, param_name, param, type_hints, short_form, negation)

    return parser


class _LazyEpilogParser(argparse.ArgumentParser):
    """ArgumentParser whose epilog is built only when help is rendered.

    The epilog lists the injected globals with live values: it configures
    matplotlib through figrecipe for the colour keys and reads
    ``./config/*.yaml``. Building it for every run cost ~0.4 s of session
    start-up although it is shown only by ``--help`` (or a usage error).
    """

    def __init__(self, *args, epilog_factory: Callable[[], str], **kwargs):
        super().__init__(*args, **kwargs)
        self._epilog_factory = epilog_factory

    def format_help(self) -> str:
        if self.epilog is None and self._epilog_factory is not None:
            self.epilog = self._epilog_factory()
        return super().format_help()


def _build_epilog(func: Callable) -> str:
    """Help-text epilog documenting the decorator-injected globals."""
    # Get actual values for deterministic items.
    caller_file = func.__globals__.get("__file__", "unknown.py")

    sdir_out = Path(os.path.splitext(caller_file)[0] + "_out")
    sdir_run_example = sdir_out / "RUNNING" / "<SESSION_ID>"

    current_pid = os.getpid()

    # Check for config YAML files and list all variables with values.
    config_status = _summarise_config_yaml_at_help_time()

    # Available colour keys (best-effort; falls back to a short list).
    try:
        import matplotlib.pyplot as plt_temp
        from figrecipe.utils._configure_mpl import configure_mpl

        _, colors_dict = configure_mpl(plt_temp)
        color_keys = ", ".join(f"'{k}'" for k in sorted(colors_dict.keys()))
    except Exception:
        color_keys = "'blue', 'red', 'green', 'yellow', 'purple', 'orange', ..."

    epilog = f"""
Global Variables Injected by @session Decorator:

    CONFIG (DotDict)
        Session configuration with ID, paths, timestamps
        Access: CONFIG['key'] or CONFIG.key (both work!)

        - CONFIG.ID
            <SESSION_ID> (created at runtime, e.g., '2025Y-11M-18D-07h53m37s_Z5MR')
        - CONFIG.FILE
            {Path(caller_file)}
        - CONFIG.SDIR_OUT
            {sdir_out}
        - CONFIG.SDIR_RUN
            {sdir_run_example}
        - CONFIG.PID
            {current_pid} (current Python process)
        - CONFIG.ARGS
            {{'arg1': '<value>'}} (parsed from command line)

{config_status}

    plt (module)
        matplotlib.pyplot configured for session

    COLORS (DotDict)
        Color palette for consistent plotting
        Access: COLORS.blue or COLORS['blue'] (both work!)

        Available keys:
            {color_keys}

        Usage:
            plt.plot(x, y, color=COLORS.blue)
            plt.plot(x, y, color=COLORS['blue'])

    rngg (RandomStateManager)
        Manages reproducible randomness

    logger (SciTeXLogger)
        Logger configured for your script
"""
    return epilog


def _summarise_config_yaml_at_help_time() -> str:
    """Best-effort listing of variables from ./config/*.yaml at --help time."""
    try:
        config_dir = Path("./config")
        if not config_dir.exists():
            return (
                "        CONFIG from YAML files:\n"
                "        (./config/ directory not found)"
            )
        yaml_files = sorted(config_dir.glob("*.yaml"))
        if not yaml_files:
            return "        CONFIG from YAML files:\n        (no .yaml files found)"
        try:
            import yaml

            all_vars = []
            for yaml_file in yaml_files:
                with open(yaml_file, "r") as f:
                    data = yaml.safe_load(f)
                if not isinstance(data, dict):
                    continue
                namespace = yaml_file.stem.upper()
                for key, value in data.items():
                    value_str = str(value)
                    if len(value_str) > 50:
                        value_str = value_str[:47] + "..."
                    all_vars.append(
                        f"        - CONFIG.{namespace}.{key} "
                        f"(from ./config/{yaml_file.name})\n"
                        f"            {value_str}"
                    )
            if all_vars:
                return "        CONFIG from YAML files:\n" + "\n".join(all_vars)
            return "        CONFIG from YAML files:\n        (no variables found)"
        except Exception:
            return (
                "        CONFIG from YAML files:\n"
                "        (unable to load at help-time, will be available "
                "at runtime)"
            )
    except Exception:
        return "        CONFIG from YAML files:\n        (unable to check at help-time)"


def _generate_short_form(param_name: str, used_short_forms: set) -> str:
    """Generate a short form for a parameter name avoiding conflicts.

    Parameters
    ----------
    param_name : str
        Full parameter name.
    used_short_forms : set
        Set of already-used short forms.

    Returns
    -------
    str or None
        Short form character/string, or ``None`` if no unique form
        can be generated.
    """
    # Strategy 1: try first letter.
    first_letter = param_name[0].lower()
    if first_letter not in used_short_forms:
        return first_letter

    # Strategy 2: try first letter of each word.
    words = param_name.replace("_", " ").replace("-", " ").split()
    if len(words) > 1:
        acronym = "".join(w[0].lower() for w in words)
        if len(acronym) == 1 and acronym not in used_short_forms:
            return acronym

    # Strategy 3: try first two letters.
    if len(param_name) >= 2:
        two_letters = param_name[:2].lower()
        if two_letters not in used_short_forms:
            return two_letters

    # Strategy 4: try each character in sequence.
    for char in param_name.lower():
        if char.isalnum() and char not in used_short_forms:
            return char

    return None


def _add_argument(
    parser: argparse.ArgumentParser,
    param_name: str,
    param: inspect.Parameter,
    type_hints: dict,
    short_form: str = None,
    negation: str = None,
) -> None:
    """Add a single argument to ``parser`` derived from ``param``.

    Parameters
    ----------
    parser : argparse.ArgumentParser
        Parser to add the argument to.
    param_name : str
        Parameter name.
    param : inspect.Parameter
        Parameter object from ``inspect.signature``.
    type_hints : dict
        Type-hints dictionary (from ``typing.get_type_hints``).
    short_form : str, optional
        Optional short form (e.g. ``'a'`` for ``-a``).
    negation : str, optional
        The option that switches a bool off (e.g. ``'--no-plot'``).
    """
    annotation = type_hints.get(param_name, param.annotation)
    param_type = _without_none(annotation)
    has_annotation = annotation is not inspect.Parameter.empty

    has_default = param.default is not inspect.Parameter.empty
    default = param.default if has_default else None
    if not has_annotation:
        param_type = _type_of_default(default)

    arg_name = f"--{param_name.replace('_', '-')}"
    arg_names = [arg_name]
    if short_form:
        arg_names.insert(0, f"-{short_form}")

    # Literal[...] → choices
    choices = None
    origin = get_origin(param_type)
    if origin is Literal:
        choices = list(get_args(param_type))
        param_type = type(choices[0]) if choices else str

    if param_type is bool:
        parser.add_argument(
            *arg_names,
            action=_SwitchAction,
            negation=negation,
            was_switched_off=annotation is bool and bool(default),
            default=default,
            help=f"(default: {default})",
        )
        return

    if (get_origin(param_type) or param_type) in _CONTAINERS:
        parser.add_argument(
            *arg_names,
            action=_SeveralAction,
            annotation=param_type,
            default=default,
            required=not has_default,
            help=f"(default: {default})" if has_default else "(required)",
        )
        return

    choices_str = f", choices: {choices}" if choices else ""
    kwargs = {
        "type": param_type,
        "help": (
            f"(default: {default}{choices_str})"
            if has_default
            else f"(required{choices_str})"
        ),
    }
    if choices:
        kwargs["choices"] = choices
    if has_default:
        kwargs["default"] = default
    else:
        kwargs["required"] = True

    parser.add_argument(*arg_names, **kwargs)


# EOF
