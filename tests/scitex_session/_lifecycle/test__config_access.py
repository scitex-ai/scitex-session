#!/usr/bin/env python3
# File: ./tests/scitex_session/_lifecycle/test__config_access.py
"""Config-access recording: which config namespaces a program read.

Unit level: a :class:`TrackedConfig` over a hand-built recorder (no session,
no files). The end-to-end path (a real ``@session`` script) is in
``tests/integration/test_config_access.py``.
"""

from __future__ import annotations

import copy
import pickle

import pytest

from scitex_session._lifecycle._config_access import (
    ConfigAccess,
    TrackedConfig,
    begin_config_access,
    finish_config_access,
)


def _tracked(*namespaces: str):
    access = ConfigAccess("run-1")
    access.loading = True
    for ns in namespaces:
        access.note_load(f"/p/config/{ns}.yaml", f"./config/{ns}.yaml")
    access.loading = False
    data = {ns.upper(): {"VALUE": i} for i, ns in enumerate(namespaces)}
    data.update({"ID": "run-1", "SDIR_RUN": "/p/out"})
    return TrackedConfig(data, access), access


def test_attribute_read_keeps_only_that_file():
    # Arrange
    config, access = _tracked("PARAMS", "UNUSED")
    # Act
    _ = config.PARAMS.VALUE
    # Assert
    assert access.report()["unread_files"] == ["/p/config/UNUSED.yaml"]


@pytest.mark.parametrize(
    "read",
    [
        lambda c: c["PARAMS"],
        lambda c: c.get("PARAMS"),
        lambda c: "PARAMS" in c,
        lambda c: getattr(c, "PARAMS", None),
        lambda c: c.pop("PARAMS"),
        lambda c: c.setdefault("PARAMS", {}),
        lambda c: setattr(c, "PARAMS", 1),
    ],
    ids=["item", "get", "in", "getattr", "pop", "setdefault", "assign"],
)
def test_every_named_access_counts_as_a_read(read):
    # Arrange
    config, access = _tracked("PARAMS")
    # Act
    read(config)
    # Assert
    assert access.report()["unread_files"] == []


def test_lower_case_name_reads_the_upper_case_namespace():
    # Arrange
    config, access = _tracked("PARAMS")
    # Act
    config.get("params")
    # Assert
    assert access.report()["read"] == ["PARAMS"]


@pytest.mark.parametrize(
    "expose",
    [
        list,
        lambda c: c.keys(),
        lambda c: c.values(),
        lambda c: c.items(),
        len,
        bool,
        lambda c: c.to_dict(),
        lambda c: c.copy(),
        str,
        repr,
        dir,
        lambda c: c == {},
        lambda c: dict(c),
        lambda c: {**c},
        copy.copy,
        copy.deepcopy,
        pickle.dumps,
        vars,
        lambda c: c._data,
    ],
    ids=[
        "iter",
        "keys",
        "values",
        "items",
        "len",
        "bool",
        "to_dict",
        "copy",
        "str",
        "repr",
        "dir",
        "eq",
        "dict()",
        "unpack",
        "copy.copy",
        "deepcopy",
        "pickle",
        "vars",
        "_data",
    ],
)
def test_exposing_the_whole_mapping_reads_every_file(expose):
    # Arrange
    config, access = _tracked("PARAMS", "UNUSED")
    # Act
    expose(config)
    report = access.report()
    # Assert
    assert (report["unread_files"], report["read"]) == ([], ["PARAMS", "UNUSED"])


def test_non_config_keys_do_not_count():
    # Arrange
    config, access = _tracked("PARAMS")
    # Act
    _ = (config.ID, config["SDIR_RUN"], config.get("MISSING"))
    # Assert
    assert access.report()["unread_files"] == ["/p/config/PARAMS.yaml"]


def test_session_reads_while_paused_do_not_count():
    # Arrange
    config, access = _tracked("PARAMS")
    # Act
    with access.paused():
        str(config)
        _ = config.PARAMS
    # Assert
    assert access.report()["whole_read"] is None


def test_is_debug_file_is_always_read():
    # Arrange: IS_DEBUG.yaml switches every DEBUG_ value of every file.
    config, access = _tracked("IS_DEBUG", "PARAMS")
    # Act
    report = access.report()
    # Assert
    assert report["unread_files"] == ["/p/config/PARAMS.yaml"]


def test_a_file_loaded_again_by_the_program_is_kept():
    # Arrange
    config, access = _tracked("PARAMS")
    # Act: the program loads the same file itself, outside the config loader.
    access.note_load("/p/config/PARAMS.yaml", "config/PARAMS.yaml")
    report = access.report()
    # Assert
    assert (report["unread_files"], report["loaded_elsewhere"]) == (
        [],
        ["/p/config/PARAMS.yaml"],
    )


def test_tracked_config_still_behaves_as_a_dotdict():
    # Arrange
    config, _ = _tracked("PARAMS")
    # Act
    config.NEW = {"A": 1}
    # Assert
    assert (config.NEW.A, config["PARAMS"]["VALUE"], config.ID) == (1, 0, "run-1")


def test_registry_round_trip_reports_once():
    # Arrange
    begin_config_access("run-x")
    # Act
    first, second = finish_config_access("run-x"), finish_config_access("run-x")
    # Assert
    assert (first["schema"], second) == (1, None)


# EOF
