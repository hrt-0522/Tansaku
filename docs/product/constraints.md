---
title: 制約
kicker: TANSAKU · 制約
lead: Tansaku を作るときに選べないことと、企画の段で合意した技術の前提。
numbered: true
meta:
  - [版, v1.0（2026-12-13。確定）]
  - [関係する文書, '[要件定義書](requirements.md)・[利用者と関係者](stakeholders.md)・[品質の要件](quality.md)']
---

## この文書について

選べないこと（arc42 の 2 節）と、企画の段で合意した技術の向き（前提）を 1 枚にまとめる。今を表す文書なので、変わったら一緒に直す。番号は消さない。やめたものは「やめた」と書いて残す。前提は ADR にした（下の表の前に対応を書いた）。

## 制約（選べないこと）

| 番号 | 制約 | 出典 |
|---|---|---|
| C-01 | 対象は Python・TypeScript（TSX を含む）・Go・Rust | [ADR 0091](../adr/0091-typescript-analysis.md)・[ADR 0094](../adr/0094-go-analysis.md)・[ADR 0095](../adr/0095-rust-analysis.md) |
| C-02 | 対象のコードは動かさない。静的解析だけで地図を作る | 抜けとセキュリティの原則 |
| C-03 | LLM は判断と言葉にすることだけに使う | [要件定義書：原則](requirements.md#6-原則) |
| C-04 | PR の差分は扱わない | 企画の段の合意 |
| C-09 | この道具自身の開発は、どの変更も Issue の起票 → ブランチ → 単体テストを先に書く → 実装 → PR → CI → main に自動マージ の順で進め、手順を飛ばさない。Issue の起票は必ずする。コミットのメッセージと PR のタイトルは Conventional Commits。CI と自動マージの仕組みは基本設計で決めて作る | 本人の決まり（2026-12-12）・[開発の約束](../development/contributing.md) |
| C-05 | 手元で動かす道具として配る。配るのはクライアント（Web・CLI・MCP・あとで VS Code の拡張）。サーバーはバックエンドでも動くようにする。途中までは本人の Mac だけで動かす | 本人の答え（2026-12-12） |
| C-06 | LLM はサーバー（バックエンド）からだけ、Claude Agent SDK で呼ぶ。クライアントは LLM を呼ばない | 本人の答え（2026-12-12） |
| C-07 | LLM の認証は段で分ける。本人の Mac だけで動かす段は、本人のサブスクリプション（プラン）の利用枠。ほかの人に配る段は API キー（Claude Console か対応するクラウド）。Agent SDK はどちらの認証でも動く。Anthropic の決まりでも、ほかの人が使う製品は API キーで認証する | 本人の答え（2026-12-12）・[Claude Code：法務とコンプライアンス（認証と認証情報の使い方）](https://code.claude.com/docs/en/legal-and-compliance)（2026-12-12 に確かめた） |

## 前提（企画の段で合意した技術の向き）

どれも ADR にした：P-01 は [ADR 0003](../adr/0003-hexagonal-architecture.md)、P-02 は [ADR 0011](../adr/0011-duckdb-graph-store.md)、P-03 は [ADR 0015](../adr/0015-client-server.md)、P-04 は [ADR 0009](../adr/0009-framework-adapters.md)。

| 番号 | 前提 |
|---|---|
| P-01 | このシステム自身をポートとアダプターの形（ヘキサゴナルアーキテクチャ）で作る |
| P-02 | 地図の置き場は DuckDB を最初に使う。置き場の口（GraphStore のポート）の後ろに隠す。追い方は再帰 CTE か DuckPGQ（スパイクで比べる）。あとで Neo4j などに替えられるようにする |
| P-03 | クライアントとサーバーを分け、Web・CLI・MCP はサーバーの同じ操作を呼ぶ |
| P-04 | フレームワークの違いはアダプターに分け、最初は FastAPI と汎用のアダプター |
