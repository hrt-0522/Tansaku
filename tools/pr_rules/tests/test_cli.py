import json

from pr_rules import cli


def write_event(tmp_path, branch, title, body):
    p = tmp_path / "event.json"
    p.write_text(
        json.dumps({"pull_request": {"head": {"ref": branch}, "title": title, "body": body}}),
        encoding="utf-8",
    )
    return p


def test_イベントの_JSON_から読んで通れば_0(tmp_path, capsys):
    p = write_event(tmp_path, "ci/32-pr-rules", "ci: PR の決まりを確かめる", "Closes #32")
    assert cli.main(["--event", str(p), "--no-issue-check"]) == 0


def test_外れたら_1_で理由を出す(tmp_path, capsys):
    p = write_event(tmp_path, "x", "x", "")
    assert cli.main(["--event", str(p), "--no-issue-check"]) == 1
    out = capsys.readouterr().out
    assert "ブランチ名" in out and "タイトル" in out and "Closes" in out
