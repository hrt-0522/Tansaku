---
title: 構成要素：層
kicker: CODE READING ASSISTANT · 層
lead: このシステム自身の層と、層の向き。ポートとアダプターの形にする。
numbered: true
meta:
  - [型, arc42 5 節]
  - [関係する文書, '[フォルダ](folders.md)・[層をまたぐ約束](contracts.md)・[ADR 0003](../adr/0003-hexagonal-architecture.md)']
---

## 層

| 層 | 持つもの | 知ってよいもの |
|---|---|---|
| ドメイン（domain） | 地図の形（点・つながり・入口・状態）、機能、流れ、段、抜けと層の違反の決まり | ドメインだけ |
| 言語（languages） | 言語ごとの「事実」の形と、事実から地図を作る結びつけの手順（最初は Python） | ドメイン |
| アプリケーション（application） | 使い方の筋（ユースケース）と、役の順番を決めるプログラム。口（ports）の定義 | ドメイン・言語 |
| アダプター（adapters） | 口の中身：取り込み（手元・Git）、読む役（tree-sitter）、フレームワーク、置き場（DuckDB）、LLM（Agent SDK） | アプリケーションの口・ドメイン・言語 |
| 入口（entrypoints） | サーバーの API・CLI・MCP。道具を組み立てる場所（composition root） | 全部 |

## 層の向き

```text
entrypoints → application → languages → domain
     ↓             ↑
  adapters ────────┘（口を実装する）
```

- 中心（domain・languages・application）は、外の道具（tree-sitter・DuckDB・Agent SDK・FastAPI）を import しない
- アダプターはアプリケーションの口を実装する。アダプターどうしは import しない
- 道具を組み立てるのは入口だけ
- 層の向きは import-linter で CI が確かめる（[開発の約束：CI の方針](../development/contributing.md#ci-の方針)。[テストの方針](../development/testing.md)）

## 役と層

[要件定義書 8 節](../product/requirements.md#8-役エージェントとプログラムの分担)の役は、アプリケーションの層のユースケースとして作る。

| 役 | ユースケース | 使う口 |
|---|---|---|
| 索引役 | リポジトリを取り込み、地図を作る | 取り込み・読む役・フレームワーク・置き場 |
| 解決役 | unresolved の呼び出しに LLM の候補を付ける | 置き場・LLM |
| 設計読み役 | 層を分け、入口をまとめて機能にする | 置き場・LLM |
| 案内役 | 流れを取り出して段で絞る。説明する。質問に答える | 置き場・LLM |
| 監査役 | 届かない関数と層の違反を出す。意味を説明する | 置き場・LLM |

LLM を使う役も、LLM の口が無ければ、プログラムだけの答え（候補なし・入口ごとの機能・説明なし）を返す。
