import pytest


@pytest.fixture
def client():
    return "c"


@pytest.fixture()
def token(client) -> str:
    return helper_for_token()


def helper_for_token():
    return "t"
