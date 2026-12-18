"""教科書の AI の文（語り役 Narrator の出力）を確かめる決まり（Issue #145・#152）。"""

from typing import Any

import pytest

from tansaku.domain import narration as N


def chapter(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "intro": "利用者がメールとパスワードでログインすると、トークンが返ります。",
        "access": "ログインしていなくても使えます。",
        "prerequisites": [
            {"term": "JWT", "explain": "署名つきの文字列で、ログインした人を表します。"}
        ],
        "steps": [
            {
                "step": 1,
                "summary": "注文を受け取り、保存した結果を返します。",
                "what": "`create_order` が注文を受け取ります。",
                "why": "入口を薄く保つためです。",
                "tip": "",
            },
            {
                "step": 2,
                "summary": "DB のセッションを用意して渡します。",
                "what": "DB のセッションを用意します。",
                "why": "",
                "tip": "with 文で後片付けをします。",
            },
        ],
        "flow": "注文はフォームから入り、検査され、保存されます。",
        "pitfalls": ["例外は入口でまとめて返します。"],
        "questions": [{"q": "注文が空のときはどうなりますか。", "a": "400 を返して終わります。"}],
    }
    base.update(over)
    return base


def test_機能の章は_はじめに_前提_各歩_流れ_つまずき_問いを持つ() -> None:
    got = N.check_chapter(chapter(), [1, 2], {"create_order"}, final=False)
    assert got.problems == []
    assert got.value is not None
    assert [s["step"] for s in got.value["steps"]] == [1, 2]
    assert got.value["steps"][0]["why"] == "入口を薄く保つためです。"
    assert got.value["prerequisites"][0]["term"] == "JWT"
    assert N.to_json(got)["origin"] == "llm"


def test_答えの無いステップ_頼んでいないステップ_長すぎ_日本語でないは頼み直す() -> None:
    raw = chapter(
        steps=[
            {"step": 1, "summary": "要点です。", "what": "x" * 600, "why": "", "tip": ""},
            {
                "step": 9,
                "summary": "要点です。",
                "what": "知らないステップです。",
                "why": "",
                "tip": "",
            },
            {"step": 3, "summary": "要点です。", "what": "only english", "why": "", "tip": ""},
        ]
    )
    got = N.check_chapter(raw, [1, 2, 3], set(), final=False)
    text = "\n".join(got.problems)
    assert got.value is None
    assert (
        "長すぎる" in text and "9" in text and "日本語" in text and "答えの無いステップ：2" in text
    )


def test_無い名前_作りの話_口語は頼み直し_最後の回は印を付けて残す() -> None:
    raw = chapter(intro="地図によると `ghost` を呼ぶんだよね。")
    first = N.check_chapter(raw, [1, 2], {"create_order"}, final=False)
    joined = "\n".join(first.problems)
    assert first.value is None
    assert "ghost" in joined and "作りの話" in joined and "口語" in joined
    last = N.check_chapter(raw, [1, 2], {"create_order"}, final=True)
    assert last.value is not None and last.unverified == ["ghost"]


def book(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "product": {
            "purpose": "品物の注文を受け付ける Web API です。",
            "problem": "店の注文を手作業で受けていた手間を減らします。",
            "users": "店の画面と、外のサービスが使います。",
        },
        "use_cases": [
            {
                "title": "注文する",
                "story": "利用者が品物を選んで注文します。",
                "entry": "app.main.create",
            }
        ],
        "glossary": [{"term": "注文", "meaning": "品物と数をまとめたものです。"}],
        "stack": [{"name": "FastAPI", "role": "HTTP の入口を作る道具です。"}],
        "design": {
            "idea": "入口・処理・データの 3 つの層に分けています。",
            "journey": "リクエストは入口で受け取られ、処理の層で検査され、DB に保存されます。",
            "where_to_add": "新しい入口は routers に足します。",
            "cautions": ["処理の層から入口を呼ばないようにします。"],
        },
        "data": [
            {
                "class": "app.models.Order",
                "represents": "1 件の注文を表します。",
                "fields": "品物と数を持ちます。",
                "lifecycle": "入口で作られ、保存されます。",
            }
        ],
    }
    base.update(over)
    return base


def test_本の前半は_目的_使い方_用語_技術_設計_データを持つ() -> None:
    got = N.check_book(book(), {"app.main.create"}, {"app.models.Order"}, set(), final=False)
    assert got.problems == []
    assert got.value is not None
    assert got.value["use_cases"][0]["entry"] == "app.main.create"
    assert got.value["data"][0]["class"] == "app.models.Order"


def test_使い方の入口とデータのクラスは_本当にあるものだけ() -> None:
    raw = book(use_cases=[{"title": "注文する", "story": "注文します。", "entry": "app.ghost"}])
    got = N.check_book(raw, {"app.main.create"}, {"app.models.Order"}, set(), final=False)
    assert got.value is None
    assert any("app.ghost" in p for p in got.problems)


def test_答えの形は_確かめる決まりと同じものから作る() -> None:
    s = N.schema(N.CHAPTER_SPEC)
    assert s["required"] == [
        "intro",
        "access",
        "prerequisites",
        "steps",
        "flow",
        "pitfalls",
        "questions",
    ]
    step = s["properties"]["steps"]["items"]
    assert step["properties"]["step"] == {"type": "integer"}
    assert N.schema(N.BOOK_SPEC)["properties"]["use_cases"]["maxItems"] == 6


def test_誰が使えるかが無い章は頼み直す() -> None:
    raw = chapter()
    del raw["access"]
    got = N.check_chapter(raw, [1, 2], {"create_order"}, final=False)
    assert got.value is None
    assert any("access" in p for p in got.problems)


def test_無理な和語_歩_版_は頼み直す() -> None:
    """ステップ・バージョンをそのまま書く（Issue #187）。"""
    for text in ("3 歩目で保存します。", "この歩みは保存します。", "移行の版ごとに表を変えます。"):
        got = N.check_chapter(chapter(flow=text), [1, 2], {"create_order"}, final=False)
        assert got.value is None, text
        assert any("ステップ" in p or "バージョン" in p for p in got.problems), text
    ok = N.check_chapter(
        chapter(flow="3 つ目のステップで保存します。バージョンごとに表を変えます。"),
        [1, 2],
        {"create_order"},
        final=False,
    )
    assert ok.problems == []


def test_頼み直すときの問題の文も_ステップと書く() -> None:
    raw = chapter(steps=[{"step": 1, "what": "受け取ります。", "why": "", "tip": ""}])
    got = N.check_chapter(raw, [1, 2], {"create_order"}, final=False)
    assert any("ステップ" in p and "2" in p for p in got.problems)
    assert not any("歩" in p for p in got.problems)


def test_各ステップには_何をして何を返すかの1文が要る() -> None:
    raw = chapter()
    del raw["steps"][0]["summary"]
    got = N.check_chapter(raw, [1, 2], {"create_order"}, final=False)
    assert got.value is None
    assert any("summary" in p for p in got.problems)


def test_頼むときの内部の言葉を書いたら頼み直す() -> None:
    raw = chapter(access="guards は空で、誰でも使えます。")
    got = N.check_chapter(raw, [1, 2], {"create_order"}, final=False)
    assert got.value is None
    assert any("guards" in p for p in got.problems)


SOURCE = "10|def create_order(form):\n11|    order = Order(**form)\n12|    session.add(order)\n"


def test_囲んだコードは_渡したソースにそのまま有る行だけ() -> None:
    known = N.Known({"create_order"}, SOURCE)
    ok = "次のように保存します。\n```python\norder = Order(**form)\nsession.add(order)\n```"
    got = N.check_chapter(chapter(flow=ok), [1, 2], known, final=False)
    assert got.value is not None, got.problems
    bad = "次のように保存します。\n```python\nsession.commit()\n```"
    first = N.check_chapter(chapter(flow=bad), [1, 2], known, final=False)
    assert first.value is None
    assert "session.commit()" in "\n".join(first.problems)
    last = N.check_chapter(chapter(flow=bad), [1, 2], known, final=True)
    assert last.value is not None and "commit" not in last.value["flow"]


def test_囲んだコードの中の名前は_名前の確かめに入れない() -> None:
    assert N.foreign_code("```python\nsession.add(order)\n```", SOURCE) == []
    assert N.foreign_code("```\nx = 1\n```", SOURCE) == ["x = 1"]
    assert N.foreign_code("`create_order` を呼びます。", SOURCE) == []


def test_Known_はソースに出てくる名前も知っている() -> None:
    k = N.Known({"a"}, SOURCE)
    assert "a" in k and "Order" in k and "ghost" not in k


def test_前のバージョンは_今のバージョンより前のものをすべて持つ() -> None:
    # Issue #261：今のバージョンから自動で作る。上げ忘れで前の文が消えないように
    n = int(N.NARRATOR_VERSION.rsplit("-", 1)[1])
    assert N.SHOWN_WHILE_REWRITING == tuple(f"narrator-{i}" for i in range(n - 1, 0, -1))
    assert "narrator-8" in N.SHOWN_WHILE_REWRITING


def test_長い章の続きは_ステップの文だけを確かめる() -> None:
    raw = {"steps": [{"step": 41, "summary": "要点です。", "what": "注文を作ります。"}]}
    got = N.check_more(raw, [41, 42], set(), final=False)
    assert got.value is None and any("42" in p for p in got.problems)
    got = N.check_more(raw, [41], set(), final=False)
    assert got.value is not None and [s["step"] for s in got.value["steps"]] == [41]


@pytest.mark.parametrize("check", [N.check_chapter, N.check_more])
@pytest.mark.parametrize(
    "invalid",
    [
        [],
        [{"step": 1}],
        [{**chapter()["steps"][0], "step": 9}],
        [{**chapter()["steps"][0], "what": " "}],
    ],
)
def test_対象があるのに検査後に何も残らなければ最終回も保存しない(
    check: Any, invalid: list[dict[str, Any]]
) -> None:
    for final in (False, True):
        got = check(chapter(steps=invalid), [1], {"create_order"}, final=final)
        assert got.problems
        assert got.value is None


@pytest.mark.parametrize("check", [N.check_chapter, N.check_more])
def test_対象なしと最終回の一部救済は保つ(check: Any) -> None:
    assert check(chapter(steps=[]), [], set(), final=True).value is not None
    raw = chapter(steps=[{"step": 1}, chapter()["steps"][1]])
    assert check(raw, [1, 2], set(), final=False).value is None
    got = check(raw, [1, 2], set(), final=True)
    assert got.value is not None
    assert [s["step"] for s in got.value["steps"]] == [2]
