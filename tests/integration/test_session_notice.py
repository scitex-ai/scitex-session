"""A script with ``@session(notify=True)``: the notice arrives, or one warning says why.

Each case is a real script in its own process, with an environment that holds
no setting of the user. The only receiver is a listener on 127.0.0.1.
"""

import http.server
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
SCRIPT = """
import sys
{before}
from scitex_session import session

@session({options})
def main({parameters}):
    {body}

if __name__ == "__main__":
    main()
"""
NOT_INSTALLED = "sys.modules['scitex_notification'] = None"


class _Listener(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.received.append(json.loads(body)["text"])
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        """Quiet."""


@pytest.fixture
def receiver():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Listener)
    server.received = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def run_script(tmp_path, receiver):
    """Run a session script whose notices can only reach ``receiver``."""

    def run(options, before="", parameters="", body="return 0", backend="webhook"):
        script = tmp_path / "analysis.py"
        script.write_text(
            SCRIPT.format(
                options=options, before=before, parameters=parameters, body=body
            )
        )
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(tmp_path),
            "TMPDIR": str(tmp_path),
            "SCITEX_DIR": str(tmp_path / ".scitex"),
            "PYTHONPATH": str(SRC),
            "SCITEX_CLEW_CAPTURE": "0",
            "SCITEX_NOTIFICATION_WEBHOOK_URL": (
                f"http://127.0.0.1:{receiver.server_port}/"
            ),
        }
        if backend:
            env["SCITEX_NOTIFICATION_DEFAULT_BACKEND"] = backend
        return subprocess.run(
            [sys.executable, str(script)],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )

    return run


def _warnings(result):
    text = result.stdout + result.stderr
    return text.count("The notice asked for with notify=True was not sent")


def test_notify_true_sends_one_notice(run_script, receiver):
    # Arrange
    pytest.importorskip("scitex_notification")
    # Act
    run_script("notify=True")
    # Assert
    assert len(receiver.received) == 1


def test_the_notice_names_the_finished_run_directory(run_script, receiver):
    # Arrange
    pytest.importorskip("scitex_notification")
    # Act
    run_script("notify=True")
    # Assert
    assert "FINISHED_SUCCESS" in receiver.received[0]


def test_a_run_that_exits_with_another_status_is_announced_as_failed(
    run_script, receiver
):
    # Arrange
    pytest.importorskip("scitex_notification")
    # Act
    run_script("notify=True", body="sys.exit(7)")
    # Assert
    assert receiver.received[0].startswith("*SciTeX session failed*")


def test_a_failed_run_is_announced_as_failed(run_script, receiver):
    # Arrange
    pytest.importorskip("scitex_notification")
    # Act
    run_script("notify=True", body="raise ValueError('broken')")
    # Assert
    assert receiver.received[0].startswith("*SciTeX session failed*")


def test_the_arguments_of_the_run_are_not_sent(run_script, receiver):
    # Arrange: an argument may be a token, and the receiver may be a chat
    pytest.importorskip("scitex_notification")
    # Act
    run_script("notify=True", parameters="label='value-of-an-argument'")
    # Assert
    assert "value-of-an-argument" not in receiver.received[0]


def test_without_notify_nothing_is_sent(run_script, receiver):
    # Arrange
    options = ""
    # Act
    run_script(options)
    # Assert
    assert receiver.received == []


def test_without_notify_nothing_is_said_about_notices(run_script):
    # Arrange
    options = ""
    # Act
    result = run_script(options, before=NOT_INSTALLED)
    # Assert
    assert _warnings(result) == 0


def test_a_missing_package_gives_one_warning(run_script):
    # Arrange
    options = "notify=True"
    # Act
    result = run_script(options, before=NOT_INSTALLED)
    # Assert
    assert _warnings(result) == 1


def test_a_missing_package_does_not_fail_the_run(run_script):
    # Arrange
    options = "notify=True"
    # Act
    result = run_script(options, before=NOT_INSTALLED)
    # Assert
    assert result.returncode == 0


def test_a_missing_backend_gives_one_warning(run_script):
    # Arrange
    pytest.importorskip("scitex_notification")
    # Act
    result = run_script("notify=True", backend=None)
    # Assert
    assert _warnings(result) == 1
