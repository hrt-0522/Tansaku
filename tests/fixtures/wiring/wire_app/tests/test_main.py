def test_root(token):
    assert token


class TestThing:
    def test_x(self, client):
        pass


def test_env(monkeypatch, tmp_path, token):
    monkeypatch.setenv("A", "1")
    tmp_path.joinpath("x")
    token.upper()
