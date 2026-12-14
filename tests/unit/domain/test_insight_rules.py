"""LLM の解説を地図と照らす決まり（ADR 0044）。形・長さ・地図にある名前だけを通す。"""

from pathlib import Path

import pytest

from tansaku.domain import insight
from tansaku.domain.map import CodeMap
from tansaku.entrypoints.composition import index

SAMPLE = Path(__file__).parents[2] / "fixtures" / "sample_repo"
SVC = "sample_app.services.orders"
ITEMS = "sample_app.services.items"


@pytest.fixture(scope="module")
def code_map() -> CodeMap:
    return index(SAMPLE)


def _mod(module: str = SVC, **kw: object) -> dict[str, object]:
    base: dict[str, object] = {
        "module": module,
        "role": "注文を受けて、品物を確かめてから注文を作る",
        "detail": "`place` が入口から呼ばれ、品物の数を確かめてから注文を作ります。",
        "layer": None,
        "key_defs": [f"{module}.OrderService.place"] if module == SVC else [],
    }
    base.update(kw)
    return base


def _check(
    code_map: CodeMap,
    raw: object,
    *,
    final: bool = False,
    asked: tuple[str, ...] = (SVC,),
    may_layer: tuple[str, ...] = (),
) -> insight.CheckedModules:
    return insight.check_modules(raw, list(asked), code_map, may_layer=set(may_layer), final=final)


def test_形が合えば通り_印が付く(code_map: CodeMap) -> None:
    got = _check(code_map, {"modules": [_mod()]})
    assert got.problems == []
    assert got.dropped == 0
    [m] = got.items
    assert m.module == SVC
    assert m.key_defs == (f"{SVC}.OrderService.place",)
    assert insight.module_json(m)["origin"] == "llm"


def test_頼んでいないモジュールと_答えの無いモジュールは問題にする(code_map: CodeMap) -> None:
    got = _check(code_map, {"modules": [_mod("sample_app.nope")]}, asked=(SVC, ITEMS))
    assert got.items == []
    assert any("sample_app.nope" in p for p in got.problems)
    assert any(SVC in p for p in got.problems)
    assert any(ITEMS in p for p in got.problems)


def test_形が崩れていれば問題にする(code_map: CodeMap) -> None:
    for raw in (None, "text", {"modules": "x"}, {"modules": [{"module": SVC}]}):
        got = _check(code_map, raw)
        assert got.items == []
        assert got.problems


def test_長すぎる文と_日本語でない文と_空の文は通さない(code_map: CodeMap) -> None:
    for kw in (
        {"role": "あ" * (insight.MAX_ROLE + 1)},
        {"detail": "あ" * (insight.MAX_DETAIL + 1)},
        {"role": "Handles orders."},
        {"detail": "  "},
    ):
        got = _check(code_map, {"modules": [_mod(**kw)]})
        assert got.items == [], kw
        assert got.problems, kw


def test_地図に無い定義は落として数える(code_map: CodeMap) -> None:
    got = _check(
        code_map, {"modules": [_mod(key_defs=[f"{SVC}.OrderService.place", f"{SVC}.ghost"])]}
    )
    [m] = got.items
    assert m.key_defs == (f"{SVC}.OrderService.place",)
    assert got.dropped == 1


def test_ほかのモジュールの定義は大事な定義にしない(code_map: CodeMap) -> None:
    got = _check(code_map, {"modules": [_mod(key_defs=[f"{ITEMS}.find"])]})
    [m] = got.items
    assert m.key_defs == ()
    assert got.dropped == 1


def test_文の中の地図に無い名前は_やり直させ_最後は印を付けて残す(code_map: CodeMap) -> None:
    raw = {"modules": [_mod(detail="`place` は `send_mail_to_admin` を呼びます。")]}
    first = _check(code_map, raw)
    assert first.items == []
    assert any("send_mail_to_admin" in p for p in first.problems)
    last = _check(code_map, raw, final=True)
    [m] = last.items
    assert m.unverified == ("send_mail_to_admin",)


def test_外のライブラリと組み込みの名前は地図にあるとみなす(code_map: CodeMap) -> None:
    ext = next(e.target for e in code_map.edges if e.target)
    raw = {"modules": [_mod(detail=f"`{ext}` と `{ext.split('.')[-1]}()` を使います。")]}
    got = _check(code_map, raw)
    assert got.problems == []


def test_層はプログラムが分けられなかったモジュールだけ受け取る(code_map: CodeMap) -> None:
    got = _check(code_map, {"modules": [_mod(layer="service")]})
    assert got.items[0].layer is None
    got = _check(code_map, {"modules": [_mod(layer="service")]}, may_layer=(SVC,))
    assert got.items[0].layer == "service"
    got = _check(code_map, {"modules": [_mod(layer="magic")]}, may_layer=(SVC,))
    assert got.items == []
    assert got.problems


def test_全体像と機能の名前を照らす(code_map: CodeMap) -> None:
    raw = {
        "overview": {
            "purpose": "品物と注文を扱う小さな Web API です。",
            "how_to_read": "まず `sample_app.main` を開き、受け口から処理へたどります。",
            "start_at": ["sample_app.main", "sample_app.ghost"],
        },
        "features": [
            {"feature": "f1", "name": "注文の受付機能", "summary": "注文を作る"},
            {"feature": "nope", "name": "なし", "summary": "無い機能"},
        ],
    }
    got = insight.check_overview(raw, code_map, ["f1", "f2"], final=True)
    assert got.overview is not None
    assert got.overview.start_at == ("sample_app.main",)
    assert [f.feature for f in got.features] == ["f1"]
    assert got.dropped == 2
    assert insight.overview_json(got.overview)["origin"] == "llm"


def test_機能の名前は_機能で終える(code_map: CodeMap) -> None:
    raw = {
        "overview": {
            "purpose": "注文を扱う API です。",
            "how_to_read": "受け口から読みます。",
            "start_at": [],
        },
        "features": [{"feature": "f1", "name": "orders", "summary": "注文を作る"}],
    }
    got = insight.check_overview(raw, code_map, ["f1"], final=False)
    assert got.features == []
    assert any("機能" in p for p in got.problems)


def test_モジュールの指紋は_中身が同じなら同じで_変われば変わる(code_map: CodeMap) -> None:
    a = insight.module_digest(code_map, SVC, "src1")
    assert a == insight.module_digest(code_map, SVC, "src1")
    assert a != insight.module_digest(code_map, SVC, "src2")
    assert a != insight.module_digest(code_map, ITEMS, "src1")


def test_ブレの度合い(code_map: CodeMap) -> None:
    a = insight.ModuleInsight(SVC, "役目", "説明", "service", ("x", "y"))
    b = insight.ModuleInsight(SVC, "役目", "説明", "service", ("x",))
    c = insight.ModuleInsight(ITEMS, "役目", "説明", None, ())
    got = insight.stability({SVC: a, ITEMS: c}, {SVC: b})
    assert got["both"] == 1
    assert got["only_one"] == 1
    assert got["layer_agree"] == 1.0
    assert got["key_defs_jaccard"] == 0.5


def test_名前の形でない記号や書き方の例には_印を付けない() -> None:
    """Issue #196：`*`・`?`・`not A and` などは名前ではない。"""
    known = {"create_order", "/orders/{id}"}
    text = (
        "`*` は名前付きの引数の印です。`?` は問いの印です。`not A and` は否定です。"
        "`with open(...) as f:` で開きます。`/orders/` に送ります。`create_order()` を呼びます。"
    )
    assert insight.unknown_terms(text, known) == []
    assert insight.unknown_terms("`ghost` と `app.ghost` と `/nowhere/`", known) == [
        "ghost",
        "app.ghost",
        "/nowhere/",
    ]
