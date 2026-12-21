---
title: 構成要素：層をまたぐ約束
kicker: TANSAKU · 層をまたぐ約束
lead: アプリケーションの口（ポート）と、口を通るものの形。詳しい型は詳細設計（データの形・API）で決める。
numbered: true
meta:
  - [型, arc42 5 節]
  - [関係する文書, '[層](layers.md)・[ADR 0003](../adr/0003-hexagonal-architecture.md)・[ADR 0009](../adr/0009-framework-adapters.md)']
---

## 口の一覧

| 口 | すること | 最初のアダプター | ADR |
|---|---|---|---|
| RepositorySource（取り込み） | 取り込み元（Git の URL と ref、または手元のフォルダ）から、Tansaku が持つワークスペースを用意する。元は書き換えない。取得ごとに独立したコピーを返し、利用中は `Workspace.lease` への参照でその世代を保つ（[ADR 0069](../adr/0069-issue-293-consistent-reimport.md)）。除く決まり（`domain/intake.py`）に通し、出どころ（`Origin`：コミット・除いた理由ごとの数）を返す。だめなら `FetchFailed`・`GitAuthFailed`・`RepoTooLarge`・`GitUnavailable` | Git（`adapters/source/git.py`）・手元のコピー（`adapters/source/local.py`） | [0020](../adr/0020-safe-fetch.md)・[0041](../adr/0041-workspace-copy.md) |
| SourceSnapshot（中身の指紋） | 読むファイルの中身から指紋を返す。地図の鍵のコミットに使う。ワークスペースの中身から作る | 手元（`adapters/source/local.py`） | [0026](../adr/0026-map-cache-by-content.md) |
| SourceParser（読む役） | 作業フォルダの Python・TypeScript・TSX・Go・Rust を読み、言語の「事実」を返す。読めなかったファイルを理由付きで返す | tree-sitter | [0005](../adr/0005-tree-sitter-parser.md)・[0091](../adr/0091-typescript-analysis.md)・[ADR 0094](../adr/0094-go-analysis.md)・[ADR 0095](../adr/0095-rust-analysis.md) |
| FrameworkAdapter（フレームワーク） | prepare：結ぶ前に型を教える。detect：入口とつながりを足す | 8 つ（[ADR 0009](../adr/0009-framework-adapters.md)） | [0009](../adr/0009-framework-adapters.md) |
| GraphStore（置き場） | 地図を残す・読む。入口から流れをたどる。届かない関数を出す。決まった問い合わせを走らせる | DuckDB | [0011](../adr/0011-duckdb-graph-store.md) |
| CredentialStore（認証の置き場） | LLM の認証を入れる・読む・消す。値を文やログに出さない。使えなければ `CredentialStoreUnavailable` | OS のキーチェーン（keyring）。テストはメモリの偽物 | [0034](../adr/0034-llm-credentials.md) |
| LlmPort（LLM） | 決めた形（JSON のスキーマ）で答えを返す。答えの形を確かめるのは呼ぶ側 | Claude Agent SDK | [0016](../adr/0016-local-distribution-and-llm-auth.md) |
| AgentModel（解説生成） | 失敗時は `LlmFailed.code` に確認できた原因を載せる。混雑制御・自動再開の対象は `LlmBusy` で知らせる | Claude Agent SDK・Codex | [0081](../adr/0081-generation-error-codes.md) |
| ChatModel（チャットの LLM） | 渡した道具（`ToolSpec`。地図への問い合わせ）だけを使って答えの文を返す。認証は `env` で受け、子のプロセスにだけ渡す。答えられなければ `LlmFailed` | Claude Agent SDK（`adapters/llm/agent_sdk.py`）。テストは偽物 | [0035](../adr/0035-chat-from-map.md)・[0040](../adr/0040-agent-sdk-without-builtin-tools.md) |

## 口を通るもの

| もの | 中身 |
|---|---|
| 事実（facts） | 言語ごとの、道具に寄らない形。Python では定義・import・呼び出し・代入・参照と、式の形（名前・属性・呼び出し・添字・型注釈など） |
| 地図（graph） | 点（モジュール・クラス・関数）・つながり（contains・imports・calls・references・decorated_by・depends）・入口。つながりの状態は resolved・candidate・unresolved・external と理由（[ADR 0007](../adr/0007-edge-status.md)） |
| 流れ（flow） | 入口から届くつながりを、最短の深さで 1 回ずつ。結べないつながりも含む |
| LLM の答え | 役ごとに決めたスキーマ。候補（結び先の点の id・確からしさ・理由）、機能（入口の id の集まり・名前・説明）など |

## 約束

- 地図は、作ったコミットと、地図の形の版（スキーマの版）に結び付ける
- 置き場の口は、置き場の道具の言葉（SQL など）を外に出さない
- LLM の答えに入っている点の id は、呼ぶ側が地図にあるか確かめる。無いものは捨て、捨てた数を出す（[横断の考え方](crosscutting.md#llm-の出力の確かめ方)）
- 口の形は `src/tansaku/application/ports.py` に置く（今あるのは GraphStore・RepositorySource・SourceParser・SourceSnapshot・FrameworkAdapter・CredentialStore・ChatModel）。既定の道具の組（読む役と 8 つのフレームワークのアダプター）は `entrypoints/composition.py` で組み立てる。アダプターどうしで分け合う決まり（読まないフォルダ）は `languages/python/layout.py` に置く。同じ口のアダプターは、同じ口の約束のテスト（`tests/contract/`）を通す。置き場はメモリの偽物と DuckDB が同じ答えを返す
- 口の形を変えるときは、ADR を足す
