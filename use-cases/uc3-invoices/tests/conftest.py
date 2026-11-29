import shutil
import socket

import pytest

from uc3 import app

# Before any test builds or runs an agent: by default the SDK sends traces to OpenAI.
app.turn_tracing_off()


@pytest.fixture(autouse=True)
def no_other_computers(tmp_path_factory):
    """No test may reach another computer. A program under test adds its own barrier on top,
    so the socket functions are put back afterwards.
    """
    saved = (socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo)
    log = tmp_path_factory.mktemp("net") / "connections.log"
    app.refuse_other_computers(log)
    yield
    socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo = saved
    assert not log.exists(), f"a test tried to reach: {log.read_text(encoding='utf-8')}"


@pytest.fixture(scope="session")
def template(tmp_path_factory):
    """One new deployment, set up once with the rp commands. Each test takes its own copy:
    setting one up takes about twenty commands.
    """
    folder = tmp_path_factory.mktemp("template") / "run"
    app.Run(folder).set_up()
    return folder


@pytest.fixture
def new_run(template):
    def make(folder):
        shutil.copytree(template, folder)
        return app.Run(folder)

    return make
