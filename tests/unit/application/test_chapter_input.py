"""章の分割前に、説明を頼む番号を呼び出し順で決める。"""

from tansaku.application.usecases import chapter_input


def test_説明済みと別の章の共有を除き同じ共有の初出だけを残す() -> None:
    rows = [
        {"order": i, "node_id": node, "status": status}
        for i, (node, status) in enumerate(
            [
                ("a", "explained"),
                ("b", "shared"),
                ("c", "shared"),
                ("d", "explain"),
                ("c", "shared"),
                ("e", "repeat"),
            ],
            1,
        )
    ]
    assert chapter_input.asked_steps(rows, "x", {"b": "y", "c": "x"}) == [3, 4]
    assert chapter_input.asked_steps(rows, "x", {}) == [4]
