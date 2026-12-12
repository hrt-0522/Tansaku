from pr_rules import cli


def test_ファイルの一覧と本文から確かめる(tmp_path):
    files = tmp_path / "files.txt"
    files.write_text("src/a.py\n", encoding="utf-8")
    body = tmp_path / "body.txt"
    body.write_text("文書の変更なし：書き方だけ", encoding="utf-8")
    assert cli.freshness_main(["--files", str(files), "--body", str(body)]) == 0


def test_外れたら_1(tmp_path, capsys):
    files = tmp_path / "files.txt"
    files.write_text("src/a.py\n\n", encoding="utf-8")
    body = tmp_path / "body.txt"
    body.write_text("", encoding="utf-8")
    assert cli.freshness_main(["--files", str(files), "--body", str(body)]) == 1
    assert "src/a.py" in capsys.readouterr().out
