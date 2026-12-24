"""The release runs its tests on GitHub's machines and builds on our own.

Four conditions belong to that split:

1. the test jobs can only read the repository and get no secret (at most the
   token of the coverage report);
2. nothing they make reaches the build or the publication;
3. the publication needs the build, the build needs tests that passed;
4. no build or publish job restores a cache that a test job could have written.
"""

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"
RELEASE = "pypi-publish-and-github-release-on-tag.yml"
HOSTED = '["ubuntu-latest"]'


def _jobs(name=RELEASE):
    return yaml.safe_load((WORKFLOWS / name).read_text())["jobs"]


# --- the same tests as before the split, on a hosted machine -------------------


def test_the_release_runs_the_tests_of_a_pull_request_on_a_hosted_machine():
    # Arrange
    pull_request = _jobs("pytest-matrix-on-ubuntu-py3-11-3-12-3-13.yml")[
        "pytest-matrix"
    ]
    # Act
    release = _jobs()["pytest-matrix"]
    # Assert
    assert (release["uses"], release["with"]["runs_on"]) == (
        pull_request["uses"],
        HOSTED,
    )


def test_the_shared_test_workflow_is_pinned_to_a_commit():
    # Arrange
    called = _jobs()["pytest-matrix"]["uses"]
    # Act
    revision = called.partition("@")[2]
    # Assert
    assert (len(revision), set(revision) <= set("0123456789abcdef")) == (40, True)


# --- 1. read only, no secret but the coverage token -----------------------------


def test_the_test_job_can_only_read_and_gets_at_most_the_coverage_token():
    # Arrange
    job = _jobs()["pytest-matrix"]
    # Act
    given = (job["permissions"], set(job["secrets"]))
    # Assert
    assert given == ({"contents": "read"}, {"CODECOV_TOKEN"})


# --- 2. nothing flows into the publication -------------------------------------


@pytest.mark.parametrize("name", ["build", "publish", "release"])
def test_no_later_job_reads_an_output_of_the_tests(name):
    # Arrange
    job = _jobs()[name]
    # Act
    reads = "needs.pytest-matrix.outputs" in yaml.safe_dump(job, width=10_000)
    # Assert
    assert not reads


def test_the_build_job_downloads_nothing():
    # Arrange
    steps = _jobs()["build"]["steps"]
    # Act
    actions = [step["uses"].split("@")[0] for step in steps if "uses" in step]
    # Assert
    assert actions == ["actions/checkout", "actions/upload-artifact"]


# --- 3. no publication without a build, no build without passed tests ----------


def test_the_build_runs_only_after_passed_tests():
    # Arrange
    job = _jobs()["build"]
    # Act
    gate = (job["needs"], job["if"])
    # Assert
    assert gate == (
        ["pytest-matrix", "runner-admission"],
        "needs.pytest-matrix.result == 'success'",
    )


@pytest.mark.parametrize(
    ("name", "needs"),
    [
        ("publish", ["build", "runner-admission"]),
        ("release", ["build", "publish", "runner-admission"]),
    ],
)
def test_the_publication_needs_the_build(name, needs):
    # Arrange
    job = _jobs()[name]
    # Act
    gate = (job["needs"], "if" in job)
    # Assert
    assert gate == (needs, False)


@pytest.mark.parametrize("function", ["always(", "failure(", "cancelled("])
def test_no_release_job_replaces_the_implicit_success_check(function):
    # Arrange
    # GitHub adds `success() &&` to a condition that names no status function.
    conditions = [str(job.get("if", "")) for job in _jobs().values()]
    # Act
    replaced = any(function in condition for condition in conditions)
    # Assert
    assert not replaced


# --- 4. no build or publication from a cache -----------------------------------


@pytest.mark.parametrize("name", ["build", "publish", "release"])
def test_no_job_around_the_publication_restores_a_cache(name):
    # Arrange
    steps = _jobs()[name]["steps"]
    # Act
    cached = [
        step
        for step in steps
        if "cache" in step.get("uses", "")
        or "cache" in step.get("with", {})
        or "setup-uv" in step.get("uses", "")
    ]
    # Assert
    assert cached == []
