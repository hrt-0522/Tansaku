---
title: スパイク報告：tree-sitter と DuckDB でコードの地図を作る
kicker: CODE READING ASSISTANT · スパイク報告
lead: 静的解析の地図を正本にし、入口から抜けなく流れを追う、という方針が成り立つかを小さく作って確かめた。LLM は使っていない。
numbered: true
meta:
  - [日付, 2026-12-12]
  - [Issue, '[#7](https://github.com/hrt-0522/code-reading-assistant/issues/7)']
  - [コード, '[spikes/graph_index/](../../spikes/graph_index/README.md)']
  - [関係する文書, '[要件定義書](../product/requirements.md)・[制約](../product/constraints.md)・[ADR](../adr/README.md)']
---

## この文書について

ある日に確かめたことの記録。あとから書き換えない。決めたことは ADR に書く（[鮮度の決まり](../README.md#鮮度の決まり)）。

## 確かめたかったこと

1. tree-sitter だけで、モジュール・クラス・関数と、呼び出し・import のつながりを、実用になる正しさで取れるか
2. 結べない呼び出し（getattr・辞書での振り分け・デコレーター・DI）を、捨てずに印を付けて残せるか
3. FastAPI のルートを、決まった手順で入口として見つけられるか
4. DuckDB の再帰 CTE で、入口からの流れと「どの入口からも届かない関数」を、実用の速さで出せるか
5. DuckPGQ が再帰 CTE の代わりになるか

## 作ったもの

ポートとアダプターの形で、小さく作った（[README](../../spikes/graph_index/README.md)）。

- **読む役**（`SourceParser` の口と tree-sitter のアダプター）：ファイルを読み、道具に寄らない「事実」（定義・import・呼び出し・代入・参照）にする
- **結びつけ役**（`resolver.py`）：事実から、決まった手順だけで点とつながりを作る。スコープごとの名前の束ね方（import・def・代入・引数）と、型注釈を使う
- **フレームワークのアダプター**（`FrameworkAdapter` の口）：FastAPI（ルート・`Depends`）・pytest（テスト関数・fixture）・`__main__`
- **置き場**（`GraphStore` の口と DuckDB のアダプター）：`nodes`・`edges`・`entry_points` の 3 つの表。流れと抜けの検査は再帰 CTE

つながりには状態を付ける。

| 状態 | 意味 |
|---|---|
| resolved | 中の定義に結べた |
| candidate | プログラムで候補まで絞れた（`getattr(self, "handle_" + kind)` の接頭辞、`DISPATCH[kind](...)` の辞書の値） |
| unresolved | 結べない。理由（attribute・parameter・unknown_name など）を付けて残す |
| external | 対象のリポジトリの外（標準ライブラリ・依存） |

## 結果

対象は 4 つ。どれも Linux のコンテナで測った。時間は秒。

| 対象 | ファイル | 行 | 関数 | 入口 | 中への呼び出しのうち結べた割合 | 結べない | 届かない関数 | 読む・結ぶ | 保存 | 抜けの検査 |
|---|---|---|---|---|---|---|---|---|---|---|
| [full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template) の backend（a79cf1c） | 40 | 2,678 | 133 | 82 | 99.5%（221 / 222） | 1 | 17 | 0.05 | 0.03 | 0.03 |
| [FastAPI](https://github.com/fastapi/fastapi) の `docs_src`（a11076c） | 493 | 9,176 | 694 | 491 | — | 54 | 73 | 0.14 | 0.04 | 0.04 |
| FastAPI のリポジトリ全体（a11076c） | 1,243 | 137,027 | 6,482 | 2,904 | 87.3%（6,918 / 7,924） | 995 | 1,816 | 1.8 | 0.11 | 0.25 |
| このリポジトリ | 43 | 2,466 | 168 | 44 | 85.3%（384 / 450） | 62 | 53 | 0.09 | 0.03 | 0.04 |

- 「中への呼び出しのうち結べた割合」は、resolved ÷（resolved ＋ candidate ＋ unresolved）。外への呼び出しは数えない
- 入口は FastAPI のルート・pytest のテスト関数・`__main__` の合計
- 入口 1 つからの流れ（再帰 CTE）は、FastAPI のリポジトリ全体（つながり 41,446 本）の入口 2,904 個で、中央値 8.8 ミリ秒・95% 点 12.7 ミリ秒・最大 18.8 ミリ秒。DuckDB のファイルは 3.4 MB

### 正しさ（Jedi と比べた）

呼び出し 1 つずつを、[Jedi](https://github.com/davidhalter/jedi) の goto と比べた（`scripts/compare_jedi.py`）。

| 対象 | 比べた呼び出し | 一致 | 食い違い | 取りこぼし（こちらは結べず、Jedi は中の定義を見つけた） |
|---|---|---|---|---|
| full-stack-fastapi-template | 805（全部） | 221 / 221 | 0 | 0 |
| FastAPI のリポジトリ全体 | 3,000（無作為） | 932 | 8 | 5（0.17%） |

- 食い違いの 8 つは、こちらの誤りではなかった。Jedi が関数の戻り値の型の方を指す（`Default(...)` を `DefaultPlaceholder` に）、関数の中のクラスの書き方、型注釈の位置のずれなど
- 取りこぼしの 5 つは、どれも unresolved の印付きで残っている（黙って消えたものは無い）。中身は、引数の型を呼ぶ側から推す（Jedi はこれをする）、for の変数の型の 2 種類
- 「外」と決めたのに実は中だった、という誤りは 0。最初の版では 11 あった（`super()` と、外のクラスを継いだクラスの `self.<属性>`）。直してテストを足した

### 届かない関数

full-stack-fastapi-template では、関数 133 のうち 17 が届かない。全部、理由が分かる。

- alembic の `upgrade`・`downgrade` と `env.py` の関数（13）：alembic が呼ぶ。アダプターが無い
- pydantic の `@model_validator` の付いたメソッドと、そこから呼ぶもの（4）：pydantic が呼ぶ

届かない関数には、決まった手順で手がかりを付ける。`external_decorator`（外のデコレーターが付いている）・`no_inbound`（どこからも呼ばれず参照もされない）・`only_from_unreached`（呼ぶのは届かない関数だけ）。

FastAPI のリポジトリ全体では 1,816。多くは、ライブラリの公開の関数（使う人が呼ぶので、リポジトリの中に入口が無い）。ライブラリには「公開の API を入口にする」アダプターが要る。

### 結べない呼び出しの中身

FastAPI のリポジトリ全体の unresolved 995 の内訳。

| 理由 | 数 | 中身 |
|---|---|---|
| attribute | 約 900 | 型の注釈の無い引数（pytest の組み込みの fixture `monkeypatch` など）、for の変数、`(a / "b").read_text()` のような式の結果 |
| parameter | 61 | 引数で渡された関数を呼ぶ（高階関数） |
| unknown_name・expression など | 約 40 | 定義の見つからない名前、式 |

場所で分けると、tests が 8 割、scripts が 2 割で、`fastapi/` の本体は 232。

### DuckPGQ

DuckDB 2.0.1 では、DuckPGQ（community 拡張）は入って読み込めるが、`CREATE PROPERTY GRAPH` の構文が通らなかった。比べられなかった。再帰 CTE で十分に速いので、今は困らない。

## 分かったこと

1. **tree-sitter と決まった手順だけで、実用になる正しさが出る**。型注釈を使うのが一番効いた。full-stack-fastapi-template では、型注釈を使う前は結べないものが 205 あり、使った後は 3、組み込みの型のリテラル（`xs = []` の `xs.append`）も足して 1 になった（`session: SessionDep` のような `Annotated` の別名と、戻り値の型）。今の FastAPI のコードは型注釈が多いので、この道具と相性がよい
2. **候補はプログラムで出せる**。`getattr` の接頭辞と辞書での振り分けは、LLM を使わずに候補まで絞れた。LLM に頼むのは、それでも残るもの（unresolved）だけでよい
3. **DI はフレームワークのアダプターで結べる**。FastAPI の `Depends`（`Annotated` の別名を import した先まで）と、pytest の fixture（引数の名前）を、決まった手順で depends のつながりにした
4. **抜けの検査には、Python の読み込みの動きが要る**。関数が動けば、そのモジュールの直下のコードも動く（`FastAPI(generate_unique_id_function=f)` の f）。これを足さないと、使われている関数を「届かない」と誤って出す
5. **DuckDB の再帰 CTE は十分に速い**。ただし、道筋（path）を持つ書き方は、ひし形の多い地図で組み合わせが増えて止まらない恐れがある。(点, 深さ) の UNION で最短の深さだけを持ち、深さに上限を付けると、輪があっても止まる
6. **書き込みは Arrow を通す**。`executemany` は 1 行ずつで、つながり 800 本に 1.2 秒かかった。Arrow の表で一度に入れると 0.03 秒になった
7. **フレームワークのアダプターが、抜けの検査の正しさを決める**。届かない関数の多くは、フレームワークが呼ぶもの（alembic・pydantic・ライブラリの公開の関数）。アダプターを足すほど、本当に使われていない関数だけが残る

## 限界（このスパイクでしていないこと）

- 引数の型を、呼ぶ側から推すこと（Jedi はする）。for の変数・内包表記の変数の型
- クラスの本体の型注釈（dataclass・pydantic の属性 `x: Foo`）を、属性の型として使うこと
- 同じ名前に何度も代入したとき、最後の 1 つしか見ない
- `__enter__` を追わない（`with A() as a` の a を A とみなす）
- `include_router` の prefix は 1 段だけ
- 対象のコードは動かしていない（[C-02](../product/constraints.md)）。`site-packages` の中は読まないので、外のライブラリの中の型は分からない

## ADR の候補

基本設計で 1 枚ずつ書く（[adr/README.md](../adr/README.md) の「書く予定の判断」に足す）。

| 判断 | スパイクで分かった根拠 |
|---|---|
| 読む道具は tree-sitter にする（Python の `ast` ではない） | 速い（13 万行で 1.8 秒）。対象の Python の版に縛られない。壊れたファイルでも読める。ほかの言語に同じ形で広げられる |
| 結ぶのは自前の決まった手順（Jedi・pyright を正本にしない） | 型注釈を使えば、Jedi とほぼ同じ正しさで、ずっと速い（Jedi は呼び出し 3,000 に 40 秒。こちらは 2.3 万の全部に 2 秒）。Jedi は正しさの照合（評価）に使う |
| つながりに 4 つの状態（resolved・candidate・unresolved・external）と理由を持つ | 結べないものを捨てずに残し、LLM に回すものを絞れる |
| 候補はまずプログラムで出し、LLM はその先だけ | getattr の接頭辞・辞書での振り分けは、プログラムで候補まで絞れた |
| DI と入口はフレームワークのアダプターに置く | FastAPI の Depends・pytest の fixture・ルートは、決まった手順で結べた |
| 抜けの検査は Python の読み込みの動き（モジュールの直下のコード）を含める | 含めないと、使われている関数を誤って出す |
| 流れの追い方は DuckDB の再帰 CTE（(点, 深さ) の UNION と深さの上限） | 入口 1 つで 20 ミリ秒以内。DuckPGQ は今の DuckDB で使えない |
| 地図の書き込みは Arrow を通す | `executemany` の 40 倍速い |

## 次にやること

- 結びつけの限界のうち、効くもの（クラスの本体の型注釈・pytest の組み込みの fixture・for の変数）を足す
- フレームワークのアダプターを足す（alembic・pydantic の validator・ライブラリの公開の API）
- 基本設計で、地図の形（点とつながりの種類・状態）をデータの形の文書にし、上の ADR を書く
- 評価に使うリポジトリは、full-stack-fastapi-template と FastAPI のリポジトリにする案。Jedi との照合を評価の 1 つにする案（[要件定義書：評価](../product/requirements.md#9-評価)）
- [U-04](../product/requirements.md#11-未決事項)（規模と時間の目標）の材料：13 万行・関数 6,500 で、地図を作るのに 2 秒。最初の版の目標は「関数 1 万で 10 秒以内」が無理のない線
