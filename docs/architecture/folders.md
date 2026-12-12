---
title: 構成要素：フォルダ
kicker: CODE READING ASSISTANT · フォルダ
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
├── src/code_reading_assistant/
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
├── clients/                  # Web の画面（あとで VS Code の拡張）
├── spikes/                   # スパイク（製品のコードではない）
├── tools/                    # 開発の道具（PR の決まりの検査など。製品のコードではない）
└── docs/
```

## 決まり

- パッケージの名前は仮に `code_reading_assistant`。製品の名前（U-08）が決まったら替える
- スパイクと開発の道具のコードは、製品のコードから import しない。道具はそれぞれの uv のプロジェクトにする。使うものは、テストを付けて `src/` に移す
- Web の画面の技術（言語・道具）は、画面の詳細設計で決める（未決：#26）
- 見本の小さなリポジトリ（テストの入力）は `tests/fixtures/` に置き、lint と型検査から外す
