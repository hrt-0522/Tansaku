---
title: 詳細設計：ロードマップの教科書
kicker: TANSAKU · 教科書
lead: ロードマップをたどれば、そのリポジトリのコードの一挙手一投足が分かる。そのために、リポジトリごとに章立ての教科書を作る。章と歩みは地図からプログラムが決め、届く関数は全部どこかで 1 回は説明する。
numbered: true
meta:
  - [型, 詳細設計（案内役）]
  - [関係する文書, '[ADR 0049](../adr/0049-roadmap-as-textbook.md)・[入口のえらび方（ロードマップの選び方）](roadmap.md)・[読む練習](reading-practice.md)・[設計読み役](../adr/0044-architect-agent-behind-the-guide.md)']
  - [コード, '`src/tansaku/application/usecases/course.py`']
---

## 1. 「理解した」の定義

次の 5 つが言えたら、そのリポジトリを理解した、とする。

| | 言えること | 教科書のどこで |
|---|---|---|
| 1. 目的 | 何のためのプロダクトで、主な機能は何か | 第 0 章 これは何か |
| 2. 構造 | 層と主な部品、それぞれの受け持ち、使う向き | 第 1 章 全体の作り |
| 3. 振る舞い | 機能ごとに、入口から何が・どの順で呼ばれ、どこで分かれ、何を返すか | 機能ごとの章 |
| 4. データ | 大事なデータがどこで作られ、使われるか | 第 2 章 大事なデータ |
| 5. 変更の見当 | ここを変えるとどの機能に響くか | 各章の確認問題（まだ） |

初心者は部品（構造）しか見ず、慣れた人は振る舞いと目的で分かっている（Hmelo-Silver と Pfeffer 2004）。だから構造の章で止めず、振る舞いの章を教科書の中心にする。

## 2. 章の並び

| 章 | id | 中身 | 項目の選び方 |
|---|---|---|---|
| これは何か | `intro` | 機能（部）の一覧と、それぞれの章 | 機能は [ADR 0037](../adr/0037-features-and-layers-without-llm.md) の分け方 |
| 全体の作り | `architecture` | 層ごとのモジュール、逆向きの依存の数 | 決まりで分けた層。テスト・見本は入れない |
| 大事なデータ | `data` | 多くの章で使われるクラス | 使われる章の数の多い順に 7 つ。残りは `omitted` |
| 機能ごとの章 | `f1`, `f2`, … | 入口からのウォークスルー（3 節） | 4 節 |
| 付録：共通の部品 | `shared` | 多くから呼ばれる末端の関数と、出てくる章 | ロードマップの段 4 の選び方から、中から別の関数へ届くものを除く |
| 付録：地図で追えないところ | `gaps` | 結べない呼び出し（どの章のどの歩みか）・どの入口からも届かない関数の数 | 全部 |

## 3. ウォークスルー（機能ごとの章）

入口から、calls・depends・references・decorated_by のつながり（LLM が足したものは使わない）で深さ優先にたどり、1 歩ずつ並べる。

- 1 つの点から出るつながりは、行の順（同じ行なら指す点の名前の順）に開く。だから歩みの並びが、ソースで呼ばれる順になる
- 歩みの状態

| 状態 | 意味 | 中を開くか |
|---|---|---|
| `explain` | この章で説明する | 開く |
| `explained` | 前の章で説明済み（`ref` の章） | 開かない |
| `shared` | 共通の部品（付録で説明） | 開かない |
| `repeat` | この章の中で前に通った点へ戻る（ぐるりと回る呼び出し） | 開かない |

- `explain` の歩みには、その関数から出る外のライブラリと結べない呼び出し（`outside`）を添える
- 章を 1 つ引くとき（`/course/{chapter}`・`--chapter`）は、ソースを tree-sitter で読み、関数の中の次を添える。対象のコードは動かさない
  - `blocks`：分かれ道（if・elif・else・for・while・with・try・except・finally・match・case）。頭の行（80 字まで）・始まりと終わりの行・外の分かれ道の数（`depth`）。中の関数・クラス・lambda には入らない
  - `exits`：関数から出る行（return・raise・yield）
  - `branch`：呼ばれた歩みに、呼ぶ側の、呼び出しの行を含む一番内側の分かれ道（無ければ null）。「どの条件のときに呼ばれるか」が分かる
- 粒度は「呼び出し＋分かれ道と出口の行」。全部の行は、歩みからコードを開いて読む
- 説明済みを開かないので、後の章ほど短くなる。研究の「解説つきの例題を先に」（Sweller と Cooper 1985）を最初の章で厚く、「慣れたら支えを減らす」（Renkl ほか 2002、Kalyuga 2007）を後の章で自然に満たす

## 4. 機能の章の選び方と並び

1. 候補の入口（テストと見本のほかの入口。[ロードマップ](roadmap.md) の 2 節と同じ）を、機能ごとに集める
2. 機能の中は、届く関数の少ない順。機能どうしは、一番小さい入口の順。DB の移行（alembic）は製品の機能の後ろに回す
3. その順にウォークスルーを作り、新しく説明する関数が 1 つも無い入口は章にせず、その機能の `same_shape`（同じ形の入口）に並べる

どの候補の入口も、章か `same_shape` のどちらかに必ず出る。

## 5. 抜けを出さない

候補の入口から届く関数は、機能の章の `explain` か、付録の共通の部品のどちらかで必ず 1 回は説明される。

- `reachable`：候補の入口から届く関数の数
- `explained`：そのうち教科書で説明する数（同じになるのが決まり）
- `unexplained`：説明しない関数の名前（空になるのが決まり。外れたら画面に出す）

確かめた数（2026-12-14）：Tansaku 自身 578/578、full-stack-fastapi-template 68/68、FastAPI 本体 432/432。

## 6. 出す形

`GET /api/maps/{id}/course`（`tansaku course <path> --json`）：

```json
{
  "functions": 143, "reachable": 68, "explained": 68, "unexplained": [],
  "parts": [{"id": "fastapi:app.api.routes.items", "name": "routes.items", "named_by": "program",
             "chapters": ["f7", "f8"], "same_shape": []}],
  "chapters": [{"id": "f7", "order": 9, "kind": "feature", "title": "POST /items/",
                "part": "fastapi:app.api.routes.items", "entry": "…", "steps": 4,
                "metrics": {"new": 3, "reach": 4}}]
}
```

`GET /api/maps/{id}/course/{chapter}`（`--chapter f7`）は、上の章の頭に `steps` と `items` を付けて返す。

- `steps[]`：`order`・`node_id`・`kind`・`depth`（入口が 0）・`via`（呼ぶ側）・`call_line`（呼ぶ側の行）・`file`・`line`・`line_end`・`status`・`ref`・`outside[]`（`raw`・`status`・`line`・`target`・`reason`）。章を 1 つ引くときは `blocks[]`（`kind`・`line`・`line_end`・`depth`・`label`）・`exits[]`（`kind`・`line`・`text`）・`branch`（`kind`・`line`・`label`）も付く（3 節）
- `items[]`：`order`・`node_id`・`label`・`file`・`line`・`metrics`・`members`（機能の章・層のモジュール・クラスを使う章・部品が出てくる章・結べない理由）
- `metrics`：機能の章 `new`・`reach`、全体の作り `violations`、データ `omitted`、地図で追えないところ `unresolved`・`unreachable`

## 7. プログラムと LLM の分担

| すること | するのは |
|---|---|
| 章の並び、機能の章の選び方、歩みの並び、説明済みの判定、抜けの数 | プログラム（この文書） |
| 各歩の分かれ道・return・例外の行 | プログラム（tree-sitter で関数の中を読む。`chapter_outline`） |
| 章の終わりの確認問題と採点 | プログラム（まだ。正解は地図が持つ） |
| 第 0 章の文、部品の受け持ち、機能の名前（「○○機能」） | LLM（設計読み役。[ADR 0044](../adr/0044-architect-agent-behind-the-guide.md)。機能の名前は「〜機能」で終わるかをプログラムが確かめ、外れたら頼み直す） |
| 各歩の 1〜3 文の説明と章のまとめ | LLM（語り役。8 節） |

LLM が無くても、章・歩み・コードの場所・地図の事実までは出る。

## 8. 語り役（Narrator）

機能の章の各歩の説明と章のまとめを、裏の仕事（設計読み役のあと、手順「Claude が教科書の章ごとに、各歩を説明する」）で書く。作りは [ADR 0044](../adr/0044-architect-agent-behind-the-guide.md) と同じ。コードは `application/usecases/narrator.py`・頼み方は `narrator_prompt.py`・照らす決まりは `domain/narration.py`。

- 頼むのは、機能の章ごとに 1 回。説明を頼むのはその章の `explain` の歩みだけ（40 まで。超えた分は `asked_omitted`）。説明済み・共通の部品の歩みは、並びが分かるように材料に入れるが、書かせない
- 材料：歩みの番号・点・深さ・呼ぶ側・状態、呼ばれる分かれ道、分かれ道と出口の行、外の呼び出し。ソースを送る許可があれば、関数の本文（頭の 60 行、行の番号つき）
- 文には、読む人に関係ない作りの話（地図・プログラム・照合など）を書かせない。設計読み役の頼み方にも同じ決まりを入れた（版を architect-2 に上げたので、解説は一度作り直す）
- 道具は渡さない（材料で足りるようにする）。答えは `{summary, steps: [{step, text}]}` の形に固定する
- 照らす：頼んだ歩みに 1 つずつ答えたか、長さ（各歩 240 字・まとめ 300 字）、日本語か、文の中の `名前` が地図にあるか。外れたら問題を添えて 1 回頼み直し、最後の回は `unverified` の印を付けて残す
- 使い回し：版（`NARRATOR_VERSION`）と材料の指紋が同じなら LLM を呼ばない。許可を変えると材料が変わるので作り直す
- 出し方：`GET /api/maps/{id}/course/{chapter}` の各歩に `text: {text, unverified, origin: "llm"}`、章に `narration: {summary, summary_unverified, origin: "llm"}`。`GET /api/maps/{id}/course` の機能（部）に、設計読み役の名前があれば `name`・`summary` を入れ、`named_by: "llm"` にする

## 9. まだ無いもの

- 章の終わりの確認問題と、5 つの「言えること」の達成の印
- 画面（章ごとのページ。Web UI と分担）
- 機能の章の並びを、層（入口の層の機能を先に）でも決めること
