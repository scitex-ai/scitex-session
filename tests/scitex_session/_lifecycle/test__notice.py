"""The notice asked for with ``notify=True``: sent, or one sentence says why not.

Nothing leaves the machine: the backend is scitex-notification's webhook
backend with a listener on 127.0.0.1 behind it.
"""

import asyncio
import http.server
import json
import os
import sys
import threading
import time

import pytest
from scitex_session._lifecycle._notice import send_notice

_PACKAGE = "scitex_notification"


class _Listener(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.received.append(json.loads(body)["text"])
        time.sleep(self.server.delay)
        self.send_response(self.server.status)
        self.end_headers()

    def log_message(self, *args):
        """Quiet."""


@pytest.fixture
def environ():
    """The environment without any SciTeX setting; put back afterwards."""
    before = dict(os.environ)
    for name in [n for n in os.environ if n.startswith("SCITEX_")]:
        del os.environ[name]
    yield os.environ
    os.environ.clear()
    os.environ.update(before)


@pytest.fixture
def without_package():
    """Python's own way to say "not installed": ``None`` in ``sys.modules``."""
    before = sys.modules.get(_PACKAGE)
    sys.modules[_PACKAGE] = None
    yield
    del sys.modules[_PACKAGE]
    if before is not None:
        sys.modules[_PACKAGE] = before


@pytest.fixture
def webhook(environ):
    """A local receiver, set as the notification backend."""
    pytest.importorskip(_PACKAGE)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Listener)
    server.received, server.status, server.delay = [], 200, 0
    threading.Thread(target=server.serve_forever, daemon=True).start()
    environ["SCITEX_NOTIFICATION_DEFAULT_BACKEND"] = "webhook"
    environ["SCITEX_NOTIFICATION_WEBHOOK_URL"] = (
        f"http://127.0.0.1:{server.server_port}/"
    )
    yield server
    server.shutdown()
    server.server_close()


async def _send_from_a_cell():
    """As in a Jupyter kernel: an event loop is already running."""
    return send_notice("main completed")


def test_the_notice_reaches_the_backend_that_is_set(webhook):
    # Arrange
    message = "main completed"
    # Act
    send_notice(message, title="SciTeX session")
    # Assert
    assert webhook.received == ["*SciTeX session*\nmain completed"]


def test_a_sent_notice_reports_no_problem(webhook):
    # Arrange
    message = "main completed"
    # Act
    problem = send_notice(message)
    # Assert
    assert problem is None


def test_a_notice_is_sent_from_inside_a_running_event_loop(webhook):
    # Arrange
    cell = _send_from_a_cell()
    # Act
    problem = asyncio.run(cell)
    # Assert
    assert problem is None


def test_a_missing_package_is_named_with_its_install_command(environ, without_package):
    # Arrange
    environ["SCITEX_NOTIFICATION_DEFAULT_BACKEND"] = "webhook"
    # Act
    problem = send_notice("main completed")
    # Assert
    assert "pip install 'scitex-session[notify]'" in problem


def test_without_a_backend_the_setting_is_named(environ):
    # Arrange
    pytest.importorskip(_PACKAGE)
    # Act
    problem = send_notice("main completed")
    # Assert
    assert "SCITEX_NOTIFICATION_DEFAULT_BACKEND" in problem


def test_a_backend_that_is_not_ready_is_named(webhook, environ):
    # Arrange
    del environ["SCITEX_NOTIFICATION_WEBHOOK_URL"]
    # Act
    problem = send_notice("main completed")
    # Assert
    assert "'webhook'" in problem


def test_a_refused_notice_says_why(webhook):
    # Arrange
    webhook.status = 500
    # Act
    problem = send_notice("main completed")
    # Assert
    assert "HTTP Error 500" in problem


def test_a_refused_notice_says_why_inside_a_running_event_loop(webhook):
    # Arrange
    webhook.status = 500
    # Act
    problem = asyncio.run(_send_from_a_cell())
    # Assert
    assert "HTTP Error 500" in problem


def test_a_backend_that_does_not_answer_does_not_hold_the_session(webhook):
    # Arrange
    webhook.delay = 2
    # Act
    problem = send_notice("main completed", timeout=0.5)
    # Assert
    assert "no answer within 0.5 s" in problem
