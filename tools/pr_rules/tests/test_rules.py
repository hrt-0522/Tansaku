from pr_rules.rules import PullRequest, check


def pr(branch="feat/12-graph-index", title="feat(spike): 地図を作る", body="Closes #12"):
    return PullRequest(branch=branch, title=title, body=body)


def open_issue(number: int) -> str | None:
    return "open"


def test_正しい_PR_は通る():
    assert check(pr(), open_issue) == []


def test_ブランチ名の形が違うと落ちる():
    errors = check(pr(branch="my-branch"), open_issue)
    assert any("ブランチ名" in e for e in errors)


def test_ブランチの型が決まりに無いと落ちる():
    errors = check(pr(branch="feature/12-x"), open_issue)
    assert any("ブランチ名" in e for e in errors)


def test_ブランチの名前の部分は英小文字のケバブケース():
    errors = check(pr(branch="feat/12-Graph_Index"), open_issue)
    assert any("ブランチ名" in e for e in errors)


def test_タイトルが_Conventional_Commits_でないと落ちる():
    errors = check(pr(title="地図を作る"), open_issue)
    assert any("タイトル" in e for e in errors)


def test_タイトルの型が決まりに無いと落ちる():
    errors = check(pr(title="feature: 地図を作る"), open_issue)
    assert any("タイトル" in e for e in errors)


def test_タイトルは_scope_と破壊の印を許す():
    assert check(pr(title="feat(store)!: 置き場を替える"), open_issue) == []


def test_タイトルの要約が空だと落ちる():
    errors = check(pr(title="feat: "), open_issue)
    assert any("タイトル" in e for e in errors)


def test_Closes_が無いと落ちる():
    errors = check(pr(body="地図を作った"), open_issue)
    assert any("Closes" in e for e in errors)


def test_Fixes_や_Resolves_も認める():
    assert check(pr(body="Fixes #12"), open_issue) == []
    assert check(pr(body="resolves #12"), open_issue) == []


def test_本文が空でも落ちるだけで例外にならない():
    errors = check(pr(body=None), open_issue)
    assert any("Closes" in e for e in errors)


def test_ブランチの番号と_Closes_の番号が合わないと落ちる():
    errors = check(pr(body="Closes #13"), open_issue)
    assert any("番号" in e for e in errors)


def test_Closes_が複数ならブランチの番号を含めば通る():
    assert check(pr(body="Closes #12\nCloses #14"), open_issue) == []


def test_Issue_が無いと落ちる():
    errors = check(pr(), lambda n: None)
    assert any("#12" in e and "無い" in e for e in errors)


def test_Issue_が閉じていると落ちる():
    errors = check(pr(), lambda n: "closed")
    assert any("#12" in e and "閉じ" in e for e in errors)


def test_Issue_を確かめない設定なら呼ばない():
    def boom(n):
        raise AssertionError("呼ばれた")

    assert check(pr(), None) == []
