---
title: スパイク報告：結べる呼び出しを増やす
kicker: CODE READING ASSISTANT · スパイク報告
lead: 1 本目のスパイクで分かった結びつけの限界のうち、効くものを決まった手順で足し、測り直した。LLM は使っていない。
numbered: true
meta:
  - [日付, 2026-12-13]
  - [Issue, '[#11](https://github.com/hrt-0522/code-reading-assistant/issues/11)']
  - [前の報告, '[tree-sitter と DuckDB でコードの地図を作る](2026-12-12-graph-index.md)']
  - [コード, '[spikes/graph_index/](../../spikes/graph_index/README.md)']
---

## この文書について

ある日に確かめたことの記録。あとから書き換えない。前の報告も書き換えず、ここに足したことと測り直した数字を書く。

## 足したこと

| 足したこと | 例 |
|---|---|
| クラスの本体の型注釈を、属性の型として使う | dataclass・pydantic の `repo: Repo` の `c.repo.get()` |
| 型注釈の付いた `self.<属性>` を先に信じる | `self.user: User = raw` |
| for と内包表記の変数の型を、回すものの型注釈から決める | `users: list[User]` の `for u in users: u.display()`、`-> list[Repo]` の関数を回す |
| pytest の fixture の型を、引数に教える | 組み込みの `monkeypatch`・`tmp_path` など。自分の fixture は戻り値の型注釈（`Generator[X, ...]` は X） |

フレームワークのアダプターに「結ぶ前に型を教える」口（`prepare`）を足した。pytest のアダプターがこれを使う。

## 測り直した数字

| 対象 | 中への呼び出しのうち結べた割合 | 結べない | 前の報告 |
|---|---|---|---|
| FastAPI のリポジトリ全体 | 89.2%（6,945 / 7,788） | 834 | 87.3%・995 |
| full-stack-fastapi-template の backend | 99.5%（221 / 222） | 1 | 同じ |

Jedi との照合（FastAPI のリポジトリ全体から無作為に 3,000）。

| | 今回 | 前の報告 |
|---|---|---|
| 一致 | 883 | 932 |
| 食い違い | 0 | 8 |
| 取りこぼし（こちらは結べず、Jedi は中の定義を見つけた） | 2（0.07%） | 5 |
| 「外」と決めたのに中だった | 0 | 0 |

- 一致の数が減ったのは、照合のやり方を直したため。呼び出しの位置を、名前の途中で当たらないように探すようにした（`Route` が `APIRouter` の中で当たっていた）。前の報告の食い違い 8 のうち 6 は、この位置のずれだった
- 取りこぼしの 2 つは、どちらも unresolved の印付きで残っている

## 分かったこと

1. **型注釈の無い入れ物を回したときは「分からない」にする**。最初は、外の入れ物（`[]` や `tuple`）を回した変数を「外」にした。すると `for app in apps: app.include_router(...)` の中のメソッドを、外と誤った。中身が中のものかもしれないので、型注釈が無ければ unresolved にした。「外と誤る」のは抜けにつながるので、いちばん避ける
2. **フレームワークは、結ぶ前にも要る**。pytest の fixture の型は、結ぶ前に分かっていないと、テストの中の呼び出しを結べない。アダプターの口は「入口とつながりを足す（`detect`）」と「結ぶ前に型を教える（`prepare`）」の 2 つにする
3. 残りの unresolved の多くは、tests と scripts にある型注釈の無い変数（`response = client.get(...)` の結果を引数で回すなど）。本体の `fastapi/` は 104

## 次にやること

- フレームワークのアダプターを足す（[#12](https://github.com/hrt-0522/code-reading-assistant/issues/12)）
- アダプターの口を 2 つ（`prepare`・`detect`）にすることを、ADR の候補に足す
