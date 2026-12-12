---
title: ADR 0009：入口と DI はフレームワークのアダプターに置く
status: accepted
date: 2026-12-13
---

## 背景

入口の見つけ方と、フレームワークが隠すつながり（DI・フレームワークが呼ぶ関数）は、フレームワークごとに違う。

## 決めたこと

- フレームワークのアダプターの口は 2 つ：結ぶ前に型を教える（prepare）と、入口とつながりを足す（detect）
- 最初のアダプター：FastAPI（ルート・include_router の prefix・Depends・本体のモデル）・pytest（テスト・fixture）・`__main__`・alembic・pydantic の validator・ライブラリの公開の API・typer・click・`[project.scripts]`
- アダプターは、フレームワークが外の名前でも、中のクラス（フレームワーク自身を読むとき）でも見つける
- アダプターには、Python のファイルのほかに設定のファイル（pyproject.toml）も渡せるようにする

## 選ばなかったもの

- 中心にフレームワークの決まりを書く

## 理由

スパイクで、アダプターを足すほど届かない関数が「本当に届かないもの」だけになった。テンプレートでは 0、FastAPI のリポジトリでは 1,798 から 174（[スパイク報告：フレームワーク](../spikes/2026-12-13-framework-adapters.md)・[スパイク報告：CLI の入口](../spikes/2026-12-13-cli-entries.md)）。

## 影響

アダプターの足し方（登録・設定で切り替え）を構成要素の文書で決める。

## 出典

- [スパイク報告：フレームワーク](../spikes/2026-12-13-framework-adapters.md)
- [スパイク報告：CLI の入口](../spikes/2026-12-13-cli-entries.md)
- [制約](../product/constraints.md) P-04
- [要件定義書](../product/requirements.md) 7.3 節
