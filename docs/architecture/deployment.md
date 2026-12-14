---
title: 配置
kicker: TANSAKU · 配置
lead: どこで何が動くか。今は本人の Mac だけ。配る段でバックエンドにも置ける形にする。
numbered: true
meta:
  - [型, arc42 7 節]
  - [関係する文書, '[文脈と範囲](context.md)・[ADR 0015](../adr/0015-client-server.md)・[ADR 0016](../adr/0016-local-distribution-and-llm-auth.md)']
---

## 段 A：本人の Mac だけ（今）

| 動くもの | どこで | つながり |
|---|---|---|
| サーバー | Mac の中のプロセス。`localhost` だけで待つ | ― |
| CLI | Mac のターミナル | サーバーの API を呼ぶ |
| MCP のサーバー | MCP のクライアント（Claude Code など）が起こすプロセス（stdio） | サーバーの API を呼ぶ |
| Desktop | Mac のアプリ（Tauri）。開くとサーバー（Engine）を子として起こし、画面を自分の窓に出す（[ADR 0056](../adr/0056-desktop-and-engine.md)） | サーバーの API を呼ぶ |
| Web の画面 | Desktop の窓か、ブラウザ。画面のファイルはサーバーが配る | サーバーの API を呼ぶ |
| 地図 | データの置き場（既定はリポジトリの `data/`）の DuckDB のファイル 1 つ。地図と開いた地図の一覧を持つ（[ADR 0043](../adr/0043-data-dir-in-duckdb.md)） | サーバーだけが読み書きする |
| LLM | Anthropic。サーバーが Agent SDK で呼ぶ。本人のサブスクリプションの利用枠 | サーバー → Anthropic |

- 取り込んだリポジトリのワークスペースも、同じデータの置き場の `workspaces/` に置く
- サーバーは、Desktop が起こす Engine（`tansaku engine`。空いている番号と起動ごとの合い言葉）か、開発用の `tansaku serve`（8765）。Desktop が使えるようになったら、launchd の常駐サーバー（8780、[ADR 0039](../adr/0039-macos-launchagent.md)）は外す
- 動いている Engine は、データの置き場の `engine.json` で見つける。同じ置き場で Engine は 1 つだけ（[入口ごと：Desktop](../design/clients/desktop.md)）
- サーバーが動いていなければ、CLI と MCP が起こす（起こし方は運用の手順で決める）

## 段 B：配る段

| 動くもの | どこで |
|---|---|
| クライアント（CLI・MCP・Web の画面・VS Code の拡張） | 使う人の手元 |
| サーバー | 使う人の手元か、バックエンド（コンテナ） |
| LLM | Anthropic。API キーで認証する |

- 誰がバックエンドを置き、誰が API キーを持つかは未決（U-01・U-02）。決めたらこの節を直し、ADR を足す
- バックエンドに置くときは、HTTPS と、使う人ごとの区別（認証）を足す。社内のコードを扱うので、セキュリティの文書で手当てを決める

## 置き方の約束

- サーバーは 1 つの Python のパッケージ（uv）。段 A も段 B も同じものを動かし、設定で切り替える（待つ場所・地図の置き場・LLM の認証）
- 地図のファイルは作り直せる。消えても、コミットから作り直す
