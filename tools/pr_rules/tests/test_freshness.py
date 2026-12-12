from pr_rules.freshness import check_freshness


def test_文書だけの変更は通る():
    assert check_freshness(["docs/README.md", "README.md"], "") == []


def test_コードと文書を一緒に変えたら通る():
    assert check_freshness(["src/a.py", "docs/design/data.md"], "") == []


def test_コードの_README_を直しても文書を直したとみなす():
    assert check_freshness(["spikes/x/src/a.py", "spikes/x/README.md"], "") == []


def test_コードだけ変えて文書を直していないと落ちる():
    errors = check_freshness(["src/a.py"], "Closes #1")
    assert errors and "文書の変更なし" in errors[0]


def test_理由を書けば通る():
    assert check_freshness(["src/a.py"], "文書の変更なし：名前を替えただけ") == []


def test_半角のコロンでも理由を書けば通る():
    assert check_freshness(["src/a.py"], "文書の変更なし: 中の書き方だけ") == []


def test_理由が空だと落ちる():
    assert check_freshness(["src/a.py"], "文書の変更なし：") != []


def test_テストと_lock_だけの変更は通る():
    files = ["tests/test_a.py", "spikes/x/tests/test_b.py", "uv.lock", "tools/y/uv.lock"]
    assert check_freshness(files, "") == []


def test_テストの見本でないコードが混ざると落ちる():
    assert check_freshness(["tests/test_a.py", "src/a.py"], "") != []


def test_CI_の設定を変えたら文書が要る():
    assert check_freshness([".github/workflows/ci.yml"], None) != []


def test_落ちた理由に変えたファイルを挙げる():
    errors = check_freshness(["src/a.py", "src/b.py"], "")
    assert "src/a.py" in errors[0] and "src/b.py" in errors[0]
