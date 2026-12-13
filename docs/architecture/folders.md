---
title: 構成要素：フォルダ
kicker: TANSAKU · フォルダ
lead: 製品のコードの置き場所。層とフォルダを 1 対 1 にする。
numbered: true
meta:
  - [型, arc42 5 節]
  - [関係する文書, '[層](layers.md)・[層をまたぐ約束](contracts.md)']
---

## リポジトリの形

```text
code-reading-assistant/
├── pyproject.toml            # サーバー・CLI・MCP の Python のパッケージ（uv）
├── src/tansaku/
│   ├── domain/               # 地図の形・機能・流れ・段・抜けの決まり
│   ├── languages/
│   │   └── python/           # Python の事実の形と結びつけの手順
│   ├── application/
│   │   ├── ports.py          # 口（取り込み・読む役・フレームワーク・置き場・LLM）
│   │   └── usecases/         # 役ごとのユースケース
│   ├── adapters/
│   │   ├── source/           # 手元・Git の取り込み
│   │   ├── parsing/          # tree-sitter（Python）
│   │   ├── frameworks/       # fastapi・pytest・script・alembic・pydantic・library・cli・project_scripts
│   │   ├── store/            # DuckDB
│   │   └── llm/              # Claude Agent SDK
│   └── entrypoints/
│       ├── server/           # サーバーの API（HTTP）と組み立て
│       ├── cli/
│       └── mcp/
├── tests/                    # 単体テスト（src と同じ形）と、見本の小さなリポジトリ
├── clients/
│   └── web/                  # Web の画面（TypeScript・React・Vite。あとで VS Code の拡張）
├── spikes/                   # スパイク（製品のコードではない）
├── tools/                    # 開発の道具（PR の決まりの検査など。製品のコードではない）
└── docs/
```

## 決まり

- パッケージの名前は `tansaku`、コマンドの名前も `tansaku`（[ADR 0027](../adr/0027-name-tansaku.md)）
- スパイクと開発の道具のコードは、製品のコードから import しない。道具はそれぞれの uv のプロジェクトにする。使うものは、テストを付けて `src/` に移す
- Web の画面は `clients/web/` に TypeScript・React・Vite で作る。作ったファイルはサーバーが配る（[ADR 0033](../adr/0033-web-client-tech.md)）
- 見本の小さなリポジトリ（テストの入力）は `tests/fixtures/` に置き、lint と型検査から外す
