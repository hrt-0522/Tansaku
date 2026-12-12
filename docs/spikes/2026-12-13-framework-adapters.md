---
title: スパイク報告：フレームワークが呼ぶ関数を入口につなぐ
kicker: CODE READING ASSISTANT · スパイク報告
lead: どの入口からも届かない関数の多くは、フレームワークが呼ぶものだった。アダプターを足し、本当に届かない関数だけが残るかを確かめた。
numbered: true
meta:
  - [日付, 2026-12-13]
  - [Issue, '[#12](https://github.com/hrt-0522/code-reading-assistant/issues/12)']
  - [前の報告, '[結べる呼び出しを増やす](2026-12-13-resolve-more.md)']
  - [コード, '[spikes/graph_index/](../../spikes/graph_index/README.md)']
---

## この文書について

ある日に確かめたことの記録。あとから書き換えない。

## 足したこと

| アダプター・決まり | すること |
|---|---|
| alembic | `versions/` の中で `revision` のあるモジュールの `upgrade`・`downgrade` と、その上の `env.py` を入口にする |
| pydantic | `@field_validator`・`@model_validator`・`@computed_field` などの付いたメソッドを、そのクラスからの depends にする（モデルを作るときに pydantic が呼ぶ） |
| FastAPI（足した分） | ルートの引数の型のクラス（本体のモデル）を depends にする（FastAPI が作って渡す）。`Annotated[X, Depends(f)]` の X は除く。FastAPI のリポジトリ自身を読んだとき（FastAPI が中のクラスになるとき）も、ルートと Depends を見つける |
| ライブラリ | いちばん上のパッケージの `__init__` が相対 import で出す名前を、公開の API として入口にする。クラスなら、`_` で始まらないメソッドと `__init__`・`__call__` も |
| Python の決まり（結びつけ役） | `__eq__`・`__call__` などの特別なメソッドを、そのクラスからの depends にする。`__init__` が動けば、そのクラスの値ができているとみなす |

## 結果

| 対象 | 届かない関数（前） | 届かない関数（今） |
|---|---|---|
| full-stack-fastapi-template の backend（関数 133） | 17 | **0** |
| FastAPI のリポジトリ全体（関数 6,482） | 1,798 | **304** |

FastAPI のリポジトリ全体で減ったのは、ほとんどが「FastAPI 自身を読むと FastAPI が中のクラスになり、ルートを見つけられなかった」ことの直し。`docs_src` と `tests` の中のルートが入口になった（入口 2,974 → 4,865）。

残りの 304 の内訳は、scripts 100・tests 90・`fastapi/` 61・docs_src 53。`fastapi/` の 61 は次のどれか。

- 引数の値として渡されるクラス（`app.add_middleware(Cls)`・`response_class=ORJSONResponse`）：フレームワークが作って呼ぶ。今は、関数の参照だけを数え、クラスの参照を数えていない
- 基底クラスの型で呼ばれるメソッドの上書き（`route.matches(...)` の `route` が `BaseRoute` の型で、`APIRoute.matches` が上書き）：今は基底のメソッドにしか結ばない
- pydantic の `__get_pydantic_core_schema__` などの特別な口

## 分かったこと

1. **アダプターを足すと、届かない関数は「本当に届かないもの」と「結びつけの限界」だけになる**。テンプレートでは 0 になった
2. **フレームワーク自身を読むと、フレームワークが外でなくなる**。アダプターは「外の名前」だけでなく「中のクラス」としても見つけないといけない
3. **基底クラスと Protocol の型で呼ばれるメソッドは、上書きの候補を出す必要がある**。このリポジトリ自身を読むと、`SourceParser` の口（Protocol）で呼ぶ `parse` から、tree-sitter のアダプターの `parse` に届かない。上書きと Protocol の形の合う実装を、プログラムで候補にできるはず
4. **入れ子の Python のプロジェクト（`spikes/graph_index/src/` のような形）では、名前の根を見つけないと、中の import を外と誤る**。このリポジトリ自身を読むと、`graph_index_spike` が外になった。`pyproject.toml` のあるフォルダと、その `src/` を名前の根にする必要がある

## 次にやること

- 入れ子のプロジェクトの名前の根を見つける（外と誤るので、先に直す）
- 上書きと Protocol の実装を候補にする。引数の値として渡されるクラスを数える
