"""AI の解説を DuckDB の表として読むビュー（Issue #208）。正本は insights の JSON。"""

from pathlib import Path
from typing import Any

import duckdb

from tansaku.adapters.store.insight_duckdb import DuckDbInsightStore

REPO = "/repo"
CHAPTER = {
    "title": "POST /orders",
    "intro": "注文を受ける章です。",
    "access": "だれでも呼べます。",
    "prerequisites": [{"term": "DI", "explain": "部品を外から渡します。"}],
    "steps": [
        {"step": 1, "node_id": "app.main.create", "summary": "受け取る", "what": "受け取ります。"},
        {
            "step": 3,
            "node_id": "app.db.save",
            "summary": "保存する",
            "what": "保存します。",
            "why": "残すためです。",
            "tip": "コミットに注意します。",
        },
    ],
    "flow": "受けて保存します。",
    "pitfalls": ["空の注文", "重複"],
    "questions": [{"q": "どこで保存しますか。", "a": "save です。"}],
    "unverified": ["ghost"],
    "origin": "llm",
}
BOOK = {
    "product": {"purpose": "目的", "problem": "課題", "users": "使う人"},
    "use_cases": [{"title": "注文する", "story": "選んで注文します。", "entry": "app.main.create"}],
    "glossary": [{"term": "注文", "meaning": "品物と数です。"}],
    "stack": [{"name": "FastAPI", "role": "入口を作ります。"}],
    "design": {"idea": "考え", "journey": "旅", "where_to_add": "足す所", "cautions": ["注意"]},
    "data": [
        {"class": "app.models.Order", "represents": "注文", "fields": "項目", "lifecycle": "流れ"}
    ],
    "unverified": [],
    "origin": "llm",
}
MODULE = {
    "insight": {
        "module": "app.main",
        "role": "入口",
        "detail": "受け口です。",
        "layer": "api",
        "key_defs": ["create"],
        "unverified": [],
        "origin": "llm",
    },
    "dropped": 0,
}


def _rows(path: Path, sql: str) -> list[tuple[Any, ...]]:
    con = duckdb.connect(str(path), read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def _store(tmp_path: Path) -> Path:
    path = tmp_path / "maps.duckdb"
    s = DuckDbInsightStore(path)
    s.put("chapter", f"{REPO}\0chapter:app.main.create", "d", CHAPTER)
    s.put("book", f"{REPO}\0book", "d", BOOK)
    s.put("module", f"{REPO}\0app.main", "d", MODULE)
    return path


def test_章は_1_行に_題と本文の項目を列で出す(tmp_path: Path) -> None:
    p = _store(tmp_path)
    assert _rows(
        p, "SELECT repo, entry, title, intro, access, flow, unverified FROM insight_chapters"
    ) == [
        (
            REPO,
            "app.main.create",
            "POST /orders",
            "注文を受ける章です。",
            "だれでも呼べます。",
            "受けて保存します。",
            1,
        )
    ]


def test_章のステップは_1_ステップ_1_行で_関数と文を列で出す(tmp_path: Path) -> None:
    p = _store(tmp_path)
    got = _rows(
        p,
        "SELECT entry, n, step, node_id, summary, what, why, tip FROM insight_chapter_steps"
        " ORDER BY n",
    )
    assert got == [
        ("app.main.create", 1, 1, "app.main.create", "受け取る", "受け取ります。", None, None),
        (
            "app.main.create",
            2,
            3,
            "app.db.save",
            "保存する",
            "保存します。",
            "残すためです。",
            "コミットに注意します。",
        ),
    ]


def test_章の言葉_つまずく所_問いは_1_つ_1_行(tmp_path: Path) -> None:
    p = _store(tmp_path)
    assert _rows(p, "SELECT entry, n, term, explain FROM insight_chapter_terms") == [
        ("app.main.create", 1, "DI", "部品を外から渡します。")
    ]
    assert _rows(p, "SELECT n, text FROM insight_chapter_pitfalls ORDER BY n") == [
        (1, "空の注文"),
        (2, "重複"),
    ]
    assert _rows(p, "SELECT n, q, a FROM insight_chapter_questions") == [
        (1, "どこで保存しますか。", "save です。")
    ]


def test_本の前半とモジュールも表で読める(tmp_path: Path) -> None:
    p = _store(tmp_path)
    assert _rows(p, "SELECT repo, purpose, problem, users, idea FROM insight_book") == [
        (REPO, "目的", "課題", "使う人", "考え")
    ]
    assert _rows(p, "SELECT n, title, entry FROM insight_use_cases") == [
        (1, "注文する", "app.main.create")
    ]
    assert _rows(p, "SELECT term, meaning FROM insight_glossary") == [("注文", "品物と数です。")]
    assert _rows(p, "SELECT name FROM insight_stack") == [("FastAPI",)]
    assert _rows(p, "SELECT class, represents FROM insight_data") == [("app.models.Order", "注文")]
    assert _rows(p, "SELECT repo, module, role, detail, layer FROM insight_modules") == [
        (REPO, "app.main", "入口", "受け口です。", "api")
    ]


def test_項目の無い古い解説でも_ビューは落ちない(tmp_path: Path) -> None:
    path = tmp_path / "maps.duckdb"
    s = DuckDbInsightStore(path)
    s.put("chapter", f"{REPO}\0chapter:x", "d", {"intro": "古い", "steps": [{"step": 1}]})
    assert _rows(path, "SELECT title, intro FROM insight_chapters") == [(None, "古い")]
    assert _rows(path, "SELECT step, node_id FROM insight_chapter_steps") == [(1, None)]
    assert _rows(path, "SELECT count(*) FROM insight_chapter_pitfalls") == [(0,)]


def test_長い章の続きのステップも_同じ章の行として出す(tmp_path: Path) -> None:
    # Issue #261：長い章は、40 ステップごとの続きを別の行（chapter_more）に残す
    path = tmp_path / "maps.duckdb"
    s = DuckDbInsightStore(path)
    s.put("chapter", f"{REPO}\0chapter:x", "d", {"steps": [{"step": 1, "what": "前"}]})
    s.put("chapter_more", f"{REPO}\0chapter:x#2", "d2", {"steps": [{"step": 41, "what": "続き"}]})
    got = _rows(path, "SELECT entry, step, what FROM insight_chapter_steps ORDER BY step")
    assert got == [("x", 1, "前"), ("x", 41, "続き")]
