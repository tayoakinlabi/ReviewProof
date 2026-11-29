import shutil

import pytest

from uc2 import app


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
