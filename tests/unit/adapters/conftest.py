import pytest

from .git_support import Git, Put, git, write


@pytest.fixture
def run_git() -> Git:
    return git


@pytest.fixture
def put() -> Put:
    return write
