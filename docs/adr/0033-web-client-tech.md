---
title: ADR 0033：Web の画面は TypeScript・React・Vite で作り、サーバーが配る
status: accepted
date: 2026-12-13
---

## 背景

Web の画面の言語と道具を、画面の詳細設計で決めることにしていた（#26）。本人は画面の見た目と使い心地にこだわる。左の見方・段の切り替え・チャット・光らせることなど、状態の多い画面になる。

## 決めたこと

- 画面は TypeScript・React・Vite で作る。置き場所は `clients/web/`
- 単体テストは Vitest と Testing Library
- 作った画面（静かなファイル）は、サーバー（`tansaku serve`）が API と同じところから配る。利用者は Node を入れなくてよい
- 画面はサーバーの API だけを呼ぶ（[ADR 0015](0015-client-server.md)）。API の形の型は OpenAPI から作る

## 選ばなかったもの

- サーバーで HTML を組み立てる（Jinja・HTMX）：状態の多い画面では、細かい動きを作り込みにくい
- 道具を使わない素の JavaScript：部品とテストが育てにくい
- Svelte・Vue：どれでも作れるが、部品と情報の多さで React を選ぶ

## 理由

画面の作り込みとテストのしやすさ。配るときは作ったファイルだけを入れるので、利用者の手間は増えない。

## 影響

- CI に Node の手順を足す。`clients/web/` を変えた PR だけで動かす（[ADR 0028](0028-fewer-actions-minutes.md) のとおり、ジョブは分けない）
- 依存とライセンスの文書に、画面の部品を足す

## 出典

- [画面](../design/ui.md)
- Issue #26
