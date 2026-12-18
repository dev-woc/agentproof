import tomllib
from importlib.metadata import version
from pathlib import Path

import agentproof


def test_version_matches_installed_metadata():
    assert agentproof.__version__ == version("agentproof")


def test_version_matches_pyproject():
    pyproject = tomllib.loads(Path(__file__).parent.parent.joinpath("pyproject.toml").read_text())
    assert pyproject["project"]["version"] == agentproof.__version__
