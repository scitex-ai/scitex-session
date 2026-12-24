#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Timestamp: "2026-05-26 (ywatanabe)"
# File: src/scitex_session/_decorator/_run.py
"""CLI execution path for the @stx.session decorator.

Holds ``_run_with_session`` (the decorator's CLI dispatcher) and
``run`` (the imperative alternative). Both call into ``_cli`` for
argparse generation and ``_lifecycle`` for start/close.
"""

from __future__ import annotations

import argparse
import inspect
import sys as sys_module
from scitex_logging import getLogger, getPlainConsole
from typing import Any, Callable

from .. import INJECTED
from .._lifecycle import close, start
from ._cli import _create_parser

# Internal logger for the decorator itself.
_decorator_logger = getLogger(__name__)


def _exit_status_of(error: BaseException) -> int:
    """The process exit status Python itself gives for an uncaught ``error``."""
    if isinstance(error, SystemExit):
        if error.code is None:
            return 0
        return error.code if isinstance(error.code, int) else 1
    return 130 if isinstance(error, KeyboardInterrupt) else 1


def _takes_no_argument(func: Callable) -> bool:
    try:
        return not inspect.signature(func).parameters
    except (TypeError, ValueError):  # a callable without a readable signature
        return False


def _log_cleanup_error(error: Exception) -> None:
    try:
        _decorator_logger.error(f"Session cleanup error: {error}")
    except Exception:
        getPlainConsole(__name__).emit(
            f"Session cleanup error: {error}", stream=sys_module.stderr
        )


def _run_with_session(
    func: Callable,
    verbose: bool,
    agg: bool,
    notify: bool,
    sdir_suffix: str,
    archive_format: str = None,
    **session_kwargs,
) -> Any:
    """Run a function with full session management.

    This is the CLI execution path invoked by :func:`session` when the
    decorated function is called with no arguments. It generates the
    argparse from the function signature, starts a session, executes
    the function with injected globals, then closes the session.

    However the function ends, the session is closed with that outcome:
    ``sys.exit(7)`` and Ctrl-C are recorded as failures, not as success. An
    error while closing is raised when the function had returned; otherwise
    the function's own exception goes on and the closing error is logged.
    """
    # Get the calling file by walking the call stack outward past every
    # scitex_session / scitex_dev wrapper frame to the *user's* script.
    # The previous ``frame.f_back.f_back`` heuristic landed on the
    # @stx.session wrapper frame whenever an outer scitex_dev decorator
    # (or any extra wrapping layer) was present, so save() then resolved
    # ``__file__`` to scitex_session/_decorator/_run.py and figures
    # routed to ``site-packages/.../decorators_out/`` instead of the
    # user's ``<script>_out/``. ``_find_user_caller_file`` shares the
    # same outward-walk used inside :func:`start`, so both paths land on
    # exactly the same user-script filename.
    # Inside a Jupyter kernel / IPython the caller is usually a CELL (no
    # file): ``caller_file`` is then None and start() resolves the notebook,
    # and ``sys.argv`` is the kernel's own command line, never parsed as the
    # function's CLI (see ``_cli_argv``).
    from .._lifecycle._start import _cli_argv, _find_user_caller

    caller_file, invocation = _find_user_caller()

    parser = _create_parser(func)
    args = parser.parse_args(_cli_argv(invocation))

    # Clean up INJECTED sentinels from args before passing to session.
    cleaned_args = argparse.Namespace(
        **{k: v for k, v in vars(args).items() if not isinstance(v, type(INJECTED))}
    )

    import matplotlib.pyplot as plt

    CONFIG, stdout, stderr, plt, COLORS, rngg = start(
        sys=sys_module,
        plt=plt,
        args=cleaned_args,
        file=caller_file,
        sdir_suffix=sdir_suffix or func.__name__,
        verbose=verbose,
        agg=agg,
        **session_kwargs,
    )

    # Logger for the user's script.
    script_logger = getLogger(func.__module__)

    # Inject session variables into the wrapped function's globals.
    func_globals = func.__globals__
    func_globals["CONFIG"] = CONFIG
    func_globals["plt"] = plt
    func_globals["COLORS"] = COLORS
    func_globals["rngg"] = rngg
    func_globals["logger"] = script_logger

    if verbose:
        _decorator_logger.info("=" * 60)
        _decorator_logger.info(
            "Injected Global Variables (available in your function):"
        )
        _decorator_logger.info("  • CONFIG - Session configuration dict")
        _decorator_logger.info(f"      - CONFIG['ID']: {CONFIG['ID']}")
        _decorator_logger.info(f"      - CONFIG['SDIR_RUN']: {CONFIG['SDIR_RUN']}")
        _decorator_logger.info(f"      - CONFIG['PID']: {CONFIG['PID']}")
        _decorator_logger.info("  • plt - matplotlib.pyplot (configured for session)")
        _decorator_logger.info("  • COLORS - CustomColors (for consistent plotting)")
        _decorator_logger.info("  • rngg - RandomStateManager (for reproducibility)")
        _decorator_logger.info(
            "  • logger - SciTeX logger (configured for your script)"
        )
        _decorator_logger.info("=" * 60)

    exit_status = 0
    result = None
    returned = False

    try:
        kwargs = vars(args)

        sig = inspect.signature(func)
        func_params = set(sig.parameters.keys())

        injection_map = {
            "CONFIG": CONFIG,
            "plt": plt,
            "COLORS": COLORS,
            "rngg": rngg,
            "logger": script_logger,
        }

        filtered_kwargs = {}

        # First, add all parsed CLI arguments.
        for k, v in kwargs.items():
            if k in func_params:
                filtered_kwargs[k] = v

        # Then, inject parameters that have INJECTED as default.
        for param_name, param in sig.parameters.items():
            if param.default != inspect.Parameter.empty and isinstance(
                param.default, type(INJECTED)
            ):
                if param_name in injection_map:
                    filtered_kwargs[param_name] = injection_map[param_name]
            elif (
                param.default is None
                and param_name in injection_map
                and filtered_kwargs.get(param_name) is None
            ):
                # `logger=None` means "not given". Passing None on hid the
                # injected global of the same name behind it, and the script
                # stopped at its first `logger.info(...)`.
                filtered_kwargs[param_name] = injection_map[param_name]

        if verbose:
            args_summary = {k: type(v).__name__ for k, v in filtered_kwargs.items()}
            _decorator_logger.info(f"Running {func.__name__} with injected parameters:")
            _decorator_logger.info(args_summary, pprint=True, indent=2)

        # Execute function.
        result = func(**filtered_kwargs)

        # Map int returns to exit status.
        if isinstance(result, int):
            exit_status = result
        else:
            exit_status = 0
        returned = True

    except BaseException as e:
        exit_status = _exit_status_of(e)
        if isinstance(e, Exception):
            _decorator_logger.error(f"Error in {func.__name__}: {e}", exc_info=True)
        raise

    finally:
        cleanup_error = None
        # Close session with error handling.
        try:
            close(
                CONFIG=CONFIG,
                verbose=verbose,
                notify=notify,
                message=f"{func.__name__} completed",
                exit_status=exit_status,
                archive_format=archive_format,
            )
        except Exception as e:
            cleanup_error = e
            _log_cleanup_error(e)

        # Final matplotlib cleanup (belt and suspenders).
        try:
            import matplotlib.pyplot as _plt

            _plt.close("all")
        except Exception:
            pass

        if cleanup_error is not None and returned:
            raise cleanup_error

    return result


def run(
    func: Callable,
    parse_args: Callable = None,
    **session_kwargs,
) -> Any:
    """Run a function with session management — explicit alternative to ``@session``.

    .. note::
       **INTERNAL / advanced.** Prefer the ``@scitex_session.session``
       decorator, which is the supported public entry point. This
       imperative runner forwards ``**session_kwargs`` straight into
       :func:`scitex_session._start`, so an unexpected keyword (e.g.
       ``run(name=...)``) surfaces as a ``TypeError`` from ``start()``.
       Reach it as ``scitex_session._run`` for power-user access; the bare
       ``scitex_session.run`` name is deprecated.

    Parameters
    ----------
    func : callable
        Function to run: with the parsed arguments as its one parameter, or
        without parameters.
    parse_args : callable, optional
        Custom argument parser. If ``None``, an argparse parser is
        auto-generated from ``func``'s signature via :func:`_create_parser`.
    **session_kwargs
        Forwarded to ``scitex_session.start``; ``verbose`` also reaches
        ``close``.

    Returns
    -------
    int
        Exit status. ``0`` on success; non-zero on failure (also re-raised).

    Example::

        def main(args):
            # ... your code ...
            return 0

        if __name__ == '__main__':
            stx.session.run(main)
    """
    # See _run_with_session above for the rationale on walking outward
    # past scitex_session / scitex_dev wrapper frames instead of
    # blindly using ``frame.f_back`` (and for the IPython cell case).
    from .._lifecycle._start import _cli_argv, _find_user_caller

    caller_file, invocation = _find_user_caller()

    if parse_args is None:
        parser = _create_parser(func)
        args = parser.parse_args(_cli_argv(invocation))
    else:
        args = parse_args()

    import matplotlib.pyplot as plt

    CONFIG, stdout, stderr, plt, COLORS, rngg = start(
        sys=sys_module,
        plt=plt,
        args=args,
        file=caller_file,
        **session_kwargs,
    )

    exit_status: int = 0
    returned = False
    try:
        if hasattr(args, "__dict__") and not _takes_no_argument(func):
            exit_status = func(args)
        else:
            exit_status = func()
        exit_status = exit_status or 0
        returned = True
    except BaseException as e:
        exit_status = _exit_status_of(e)
        if isinstance(e, Exception):
            _decorator_logger.error(f"Error: {e}", exc_info=True)
        raise
    finally:
        try:
            close(
                CONFIG=CONFIG,
                exit_status=exit_status,
                verbose=session_kwargs.get("verbose", True),
            )
        except Exception as e:
            if returned:
                raise
            _log_cleanup_error(e)

    return exit_status


# EOF
