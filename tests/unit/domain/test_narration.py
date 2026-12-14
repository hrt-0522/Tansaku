"""教科書の各歩の説明（Narrator の出力）を地図と照らす決まり（Issue #145）。"""

from tansaku.domain import narration as N


def test_頼んだ歩みに1つずつ日本語で答えたら通す() -> None:
    raw = {
        "summary": "注文を受け付けて保存する流れです。",
        "steps": [
            {"step": 1, "text": "`create_order` が注文を受け取ります。"},
            {"step": 2, "text": "DB のセッションを用意します。"},
        ],
    }
    got = N.check_chapter(raw, [1, 2], {"create_order"}, final=False)
    assert got.problems == []
    assert got.summary == "注文を受け付けて保存する流れです。"
    assert [(t.step, t.text, t.unverified) for t in got.steps] == [
        (1, "`create_order` が注文を受け取ります。", ()),
        (2, "DB のセッションを用意します。", ()),
    ]


def test_答えの無い歩み_頼んでいない歩み_長すぎる_日本語でないは問題にする() -> None:
    raw = {
        "summary": "流れです。",
        "steps": [
            {"step": 1, "text": "x" * (N.MAX_STEP_TEXT + 1)},
            {"step": 9, "text": "知らない歩みです。"},
            {"step": 3, "text": "only english"},
        ],
    }
    got = N.check_chapter(raw, [1, 2, 3], set(), final=False)
    text = "\n".join(got.problems)
    assert "長すぎる" in text and "頼んでいない歩み：9" in text
    assert "日本語" in text and "答えの無い歩み：2" in text
    assert got.steps == []


def test_地図に無い名前は_最後の回だけ印を付けて残す() -> None:
    raw = {"summary": "流れです。", "steps": [{"step": 1, "text": "`ghost` を呼びます。"}]}
    first = N.check_chapter(raw, [1], {"real"}, final=False)
    assert first.steps == [] and "ghost" in first.problems[0]
    last = N.check_chapter(raw, [1], {"real"}, final=True)
    assert last.steps[0].unverified == ("ghost",)


def test_形が違えば全部やり直し() -> None:
    got = N.check_chapter({"oops": 1}, [1], set(), final=False)
    assert got.problems and got.summary is None and got.steps == []
