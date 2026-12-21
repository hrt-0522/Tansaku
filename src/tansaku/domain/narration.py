"""教科書の AI の文（語り役 Narrator の出力）と、それを確かめる決まり（Issue #145・#152・ADR 0049）。

読む人：プログラミングを始めて半年ほどの人が、既存のプロジェクトに入って 1〜2 時間でリポジトリをつかむ。
だから AI には、呼び出しの言いかえではなく、目的・理由・データの流れ・つまずく所を、技術書の文で厚く書かせる。

確かめること（ADR 0044 と同じ考え方。外れたら 1 回だけ頼み直し、最後の回は印を付けて残す）：
- 形（決めた項目と並び）・長さ・日本語か
- 文の中の `名前` が本当にあるか（地図の点・ファイル・外の名前）
- 読む人に関係ない作りの話（地図・照合 など）と、口語を書いていないか
- 使い方の入口・データのクラス・説明するステップの番号が、頼んだものの中にあるか
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from tansaku.domain.insight import _JA, unknown_terms

NARRATOR_VERSION = "narrator-11"  # 頼み方を変えたら上げる。上げると作り直す
# 作り直しが終わるまで画面に出してよい、前のバージョン（新しい順。Issue #259）。
# 今のバージョンから自動で作る（Issue #261）
SHOWN_WHILE_REWRITING: tuple[str, ...] = tuple(
    f"narrator-{i}" for i in range(int(NARRATOR_VERSION.rsplit("-", 1)[1]) - 1, 0, -1)
)
# このバージョンから、指紋に章の id（並びの番号）を入れない（Issue #261）
STABLE_DIGEST_FROM = 9

# 作りの話（読む人に関係ない）と、口語。どちらも書かせない
IMPLEMENTATION_WORDS = (
    "地図",
    "照合",
    "guards",
    "explained_in",
    "definitions",
    "asked",
    "照らし",
    "材料",
    "ウォークスルー",
    "プログラムが決め",
    "解析で",
)
# ふつうに使う言葉を、無理な和語に置き換えない（ステップ・バージョン。Issue #187）
FORCED_WORDS = re.compile("歩み|各歩|歩目|版|[0-9０-９]+\\s*歩")
COLLOQUIAL = re.compile(r"じゃん|だよね|だよな|っぽい|みたいな|かなと思|なんだ。|だね。|よね。")


@dataclass(frozen=True)
class Text:
    limit: int
    required: bool = True
    ja: bool = True  # 用語や道具の名前（JWT・FastAPI）は日本語でなくてよい


@dataclass(frozen=True)
class OneOf:
    """頼んだものの中のどれか（ステップの番号・入口・クラスの id）。choices の名前で渡す。"""

    choices: str


@dataclass(frozen=True)
class Obj:
    fields: dict[str, Any]


@dataclass(frozen=True)
class List:
    item: Any
    max_items: int
    min_items: int = 0


CHAPTER_SPEC = Obj(
    {
        "intro": Text(700),
        "access": Text(300),
        "prerequisites": List(Obj({"term": Text(40, ja=False), "explain": Text(400)}), 5),
        "steps": List(
            Obj(
                {
                    "step": OneOf("steps"),
                    "summary": Text(80),
                    "what": Text(500),
                    "why": Text(400, required=False),
                    "tip": Text(400, required=False),
                }
            ),
            60,
        ),
        "flow": Text(900),
        "pitfalls": List(Text(300), 5),
        "questions": List(Obj({"q": Text(200), "a": Text(500)}), 3),
    }
)

# 長い章の続き（Issue #261）。ステップの文だけを頼む
MORE_SPEC = Obj({"steps": CHAPTER_SPEC.fields["steps"]})

BOOK_SPEC = Obj(
    {
        "product": Obj({"purpose": Text(900), "problem": Text(700), "users": Text(500)}),
        "use_cases": List(
            Obj({"title": Text(40), "story": Text(500), "entry": OneOf("entries")}), 6, 1
        ),
        "glossary": List(Obj({"term": Text(40, ja=False), "meaning": Text(300)}), 15),
        "stack": List(Obj({"name": Text(60, ja=False), "role": Text(300)}), 10),
        "design": Obj(
            {
                "idea": Text(900),
                "journey": Text(1400),
                "where_to_add": Text(900),
                "cautions": List(Text(300), 5),
            }
        ),
        "data": List(
            Obj(
                {
                    "class": OneOf("classes"),
                    "represents": Text(400),
                    "fields": Text(600),
                    "lifecycle": Text(600),
                }
            ),
            10,
        ),
    }
)


@dataclass
class Checked:
    value: dict[str, Any] | None = None
    problems: list[str] = field(default_factory=list)
    unverified: list[str] = field(default_factory=list)


class Known(set[str]):
    """文に書いてよい名前：地図の名前に、渡したソースと README にそのまま出てくる名前を足したもの（Issue #194）。

    blob は渡したソースの全文。``` で囲んだコードが本当にあるかの確かめにも使う（Issue #253）。
    """

    def __init__(self, base: set[str], blob: str) -> None:
        super().__init__(base)
        self.blob = blob
        self.underscore_steps: set[int] = set()
        self.headers_by_step: dict[int, set[str]] = {}
        self.filenames_by_step: dict[int, set[str]] = {}
        self.name_blob = blob

    def __contains__(self, name: object) -> bool:
        if set.__contains__(self, name):
            return True
        if not isinstance(name, str) or len(name) < 2 or name not in self.name_blob:
            return False
        if "." in name and all(part.isidentifier() for part in name.split(".")):
            return re.search(rf"(?<![\w.]){re.escape(name)}(?!\w)", self.name_blob) is not None
        return True


_FENCE = re.compile(r"```[^\n`]*\n(.*?)\n?```", re.DOTALL)


def foreign_code(text: str, source: str) -> list[str]:
    """``` で囲んだコードの行のうち、渡したソースにそのまま無いもの（Issue #253）。空の行は見ない。"""
    out: list[str] = []
    for block in _FENCE.findall(text):
        for line in block.splitlines():
            t = line.strip()
            if t and t not in source and t not in out:
                out.append(t)
    return out


class _Checker:
    def __init__(self, known: set[str], choices: dict[str, set[Any]]) -> None:
        self.known = known
        self.choices = choices
        self.problems: list[str] = []
        self.unverified: list[str] = []
        self.soft: list[str] = []  # 最後の回なら印を付けて残す問題

    def text(self, raw: Any, spec: Text, where: str, step: int | None) -> str | None:
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            if spec.required:
                self.problems.append(f"{where} が空")
            return None if raw is None else ""
        if not isinstance(raw, str):
            self.problems.append(f"{where} は文字で書く")
            return None
        v: str = raw.strip()
        if len(v) > spec.limit:
            self.problems.append(f"{where} が長すぎる（{len(v)} 字。{spec.limit} 字まで）")
            return None
        if spec.ja and not _JA.search(v):
            self.problems.append(f"{where} は日本語で書く")
            return None
        blob = getattr(self.known, "blob", None)
        if isinstance(blob, str):
            for line in foreign_code(v, blob):
                self.problems.append(
                    f"{where}：渡したソースに無いコードを ``` で囲んでいる：{line}。そのまま写す"
                )
            # 最後の回でも、ソースに無いコードの欄は残さない（無いことを足さない）
            v = _FENCE.sub(
                lambda m: "" if foreign_code(m.group(0), blob) else m.group(0), v
            ).strip()
        local = None
        headers = None
        filenames = None
        if step is not None and isinstance(self.known, Known):
            local = step in self.known.underscore_steps
            if self.known.filenames_by_step:
                filenames = self.known.filenames_by_step.get(step, set())
            if self.known.headers_by_step:
                # 別のステップのハイフン付きヘッダー名も検査するが、根拠は共有しない。
                headers = self.known.headers_by_step.get(step, set())
        for name in unknown_terms(
            _FENCE.sub("", v),
            self.known,
            local_underscore=local,
            local_headers=headers,
            local_filenames=filenames,
        ):
            if name not in self.unverified:
                self.unverified.append(name)
                self.soft.append(f"{where}：本当には無い名前を書いている：{name}")
        for w in IMPLEMENTATION_WORDS:
            if w in v:
                self.soft.append(f"{where}：読む人に関係ない作りの話（{w}）を書いている")
        if FORCED_WORDS.search(v):
            self.soft.append(
                f"{where}：「歩」「版」を使っている。「ステップ」「バージョン」とふつうの言葉で書く"
            )
        if COLLOQUIAL.search(v):
            self.soft.append(f"{where}：口語を使っている。です・ます調の書き言葉にする")
        return v

    def check(self, v: Any, spec: Any, where: str, step: int | None = None) -> Any:
        if isinstance(spec, Text):
            return self.text(v, spec, where, step)
        if isinstance(spec, OneOf):
            if v not in self.choices.get(spec.choices, set()):
                self.problems.append(f"{where}：頼んだものに無い値 {v}")
                return None
            return str(v) if isinstance(v, str) else v
        if isinstance(spec, Obj):
            if not isinstance(v, dict):
                self.problems.append(f"{where} の形が違う（object が要る）")
                return None
            if "step" in spec.fields:
                step = v.get("step")
            out = {}
            for k, sub in spec.fields.items():
                got = self.check(v.get(k), sub, f"{where}.{k}" if where else k, step)
                if got is None and not (isinstance(sub, Text) and not sub.required):
                    return None
                out[k] = got if got is not None else ""
            return out
        if isinstance(spec, List):
            if not isinstance(v, list):
                self.problems.append(f"{where} は並びで書く")
                return None
            if len(v) < spec.min_items:
                self.problems.append(f"{where} は {spec.min_items} つ以上書く")
            items = []
            for i, item in enumerate(v[: spec.max_items], start=1):
                got = self.check(item, spec.item, f"{where}[{i}]")
                if got is not None:
                    items.append(got)
            return items
        raise TypeError(spec)


def _check(
    raw: Any, spec: Obj, known: set[str], choices: dict[str, set[Any]], *, final: bool
) -> Checked:
    c = _Checker(known, choices)
    value = c.check(raw, spec, "")
    problems = c.problems + ([] if final else c.soft)
    if problems and not final:
        return Checked(None, problems, c.unverified)
    return Checked(value, problems, c.unverified)


def check_chapter(raw: Any, asked: Sequence[int], known: set[str], *, final: bool) -> Checked:
    """機能の章の文。asked は説明を頼んだステップの番号。どれにも 1 つずつ答える。"""
    return _check_steps(raw, CHAPTER_SPEC, asked, known, final=final)


def check_more(raw: Any, asked: Sequence[int], known: set[str], *, final: bool) -> Checked:
    """長い章の続きの文（ステップだけ。Issue #261）。決まりは章のステップと同じ。"""
    return _check_steps(raw, MORE_SPEC, asked, known, final=final)


def has_explanation(payload: dict[str, Any], asked: Sequence[int]) -> bool:
    """検査済みの回答や保存済みの文に、今回頼んだステップの解説が残っているか。"""
    steps = payload.get("steps")
    return isinstance(steps, list) and any(
        isinstance(s, dict)
        and s.get("step") in asked
        and isinstance(s.get("what"), str)
        and s["what"].strip()
        and isinstance(s.get("summary"), str)
        and s["summary"].strip()
        for s in steps
    )


def _check_steps(
    raw: Any, spec: Obj, asked: Sequence[int], known: set[str], *, final: bool
) -> Checked:
    got = _check(raw, spec, known, {"steps": set(asked)}, final=final)
    items = raw.get("steps") if isinstance(raw, dict) else None
    seen = [s.get("step") for s in items if isinstance(s, dict)] if isinstance(items, list) else []
    missing = [n for n in asked if n not in seen]
    dup = sorted({n for n in seen if isinstance(n, int) and seen.count(n) > 1})
    extra = [f"答えの無いステップ：{n}" for n in missing] + [
        f"同じステップが 2 回ある：{n}" for n in dup
    ]
    if extra and not final:
        return Checked(None, got.problems + extra, got.unverified)
    got.problems += extra
    if got.value is not None:
        got.value["steps"] = sorted(
            {s["step"]: s for s in got.value["steps"]}.values(), key=lambda s: s["step"]
        )
        # 最終回は一部だけでも残すが、対象があるのに全件落ちた回は保存しない。
        if asked and not has_explanation(got.value, asked):
            return Checked(None, got.problems, got.unverified)
    return got


DATA_SPEC = Obj({"data": BOOK_SPEC.fields["data"]})


def data_rows(book: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """クラスごとに必須の説明がそろった最初の一件を使う。旧キャッシュも同じ判定。"""
    rows: dict[str, dict[str, Any]] = {}
    items = book.get("data")
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and all(
            isinstance(item.get(k), str) and item[k].strip()
            for k in ("class", "represents", "fields", "lifecycle")
        ):
            rows.setdefault(item["class"], item)
    return rows


def check_data(raw: Any, classes: set[str], known: set[str]) -> Checked:
    return _check(raw, DATA_SPEC, known, {"classes": classes}, final=True)


def check_book(
    raw: Any, entries: set[str], classes: set[str], known: set[str], *, final: bool
) -> Checked:
    """第 0〜2 章（このプロダクトについて・全体の作り・大事なデータ）の文。"""
    # データの欠落は本全体を再送せず、対象のクラスだけ別途補う。
    if isinstance(raw, dict):
        raw = {**raw, "data": list(data_rows(raw).values())}
    return _check(raw, BOOK_SPEC, known, {"entries": entries, "classes": classes}, final=final)


def to_json(c: Checked) -> dict[str, Any]:
    return {**(c.value or {}), "unverified": list(c.unverified), "origin": "llm"}


def schema(spec: Any) -> dict[str, Any]:
    """答えの形（JSON Schema）。確かめる決まりと同じものから作る。"""
    if isinstance(spec, Text):
        return {"type": "string", "maxLength": spec.limit}
    if isinstance(spec, OneOf):
        return {"type": "integer"} if spec.choices == "steps" else {"type": "string"}
    if isinstance(spec, Obj):
        return {
            "type": "object",
            "properties": {k: schema(v) for k, v in spec.fields.items()},
            "required": list(spec.fields),
            "additionalProperties": False,
        }
    if isinstance(spec, List):
        return {"type": "array", "items": schema(spec.item), "maxItems": spec.max_items}
    raise TypeError(spec)
