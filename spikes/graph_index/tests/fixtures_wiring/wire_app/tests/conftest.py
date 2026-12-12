import pytest

from ..naming import make_id


@pytest.fixture
def client():
    return make_id


@pytest.fixture()
def token(client):
    return helper_for_token()


def helper_for_token():
    return "t"
