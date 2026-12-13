---
title: 運用の手順（MacBook で常駐させる）
kicker: TANSAKU · 運用
lead: MacBook のログイン中ずっと、サーバー（API と Web の画面）を動かしておく。入れる・様子を見る・更新・止まったとき・外すの手順。
numbered: true
meta:
  - [型, 手順書]
  - [関係する文書, '[ADR 0039](../adr/0039-macos-launchagent.md)・[Web](../design/clients/web.md)']
  - [コード, '`tools/macos_service/`']
---

## 1. 形

| もの | 場所 |
|---|---|
| 画面と API | http://127.0.0.1:8780/ （127.0.0.1 だけで待つ。開発の `tansaku serve` の 8765 とは別） |
| 動かす専用のクローン | `~/.local/share/tansaku/app`（開発用のクローンとは別。ブランチを切り替えても止まらない） |
| LaunchAgent | `~/Library/LaunchAgents/dev.tansaku.server.plist`（サーバー）・`dev.tansaku.update.plist`（更新） |
| ログ | `~/Library/Logs/Tansaku/server.log`・`update.log` |
| 動かしている main の sha | `~/.local/share/tansaku/deployed-sha` |

- サーバー：ログインで起動し、落ちたら 10 秒おいて起き直す（`KeepAlive`）
- 更新：5 分おきに `origin/main` を確かめ、進んでいれば取り込み（`git reset --hard`）、Python の依存と画面を作り直し、サーバーを起き直させる。作るのが落ちたら、動いているサーバーはそのままにし、次の回にやり直す
- plist には PATH しか入れない。LLM の認証はキーチェーンに残す（[ADR 0034](../adr/0034-llm-credentials.md)）

## 2. 入れる

開発用のクローンで、次を 1 回動かす（何度動かしてもやり直せる）。

```sh
uv run --project tools/macos_service tansaku-service install
```

要るもの：`uv`・`git`・`npm`（`node`）。GitHub からの取り込みは、`git` の認証（キーチェーン）をそのまま使う。

## 3. 様子を見る

```sh
uv run --project tools/macos_service tansaku-service status
tail -f ~/Library/Logs/Tansaku/server.log
tail -f ~/Library/Logs/Tansaku/update.log
```

## 4. 止まったとき

| 様子 | すること |
|---|---|
| 画面が開かない | `status` を見る。`server.log` の最後を読む |
| 何度も起き直している | `server.log` の例外を直して main に入れる。急ぐときは `launchctl kickstart -k gui/$(id -u)/dev.tansaku.server` |
| main を入れたのに変わらない | `update.log` の「落ちた」を読む。すぐ取り込むなら `launchctl kickstart gui/$(id -u)/dev.tansaku.update` |
| 8780 が使われている | `lsof -iTCP:8780 -sTCP:LISTEN` で何が使っているかを見る |
| plist やクローンが壊れた | `install` をもう一度動かす |

## 5. 外す

```sh
uv run --project tools/macos_service tansaku-service uninstall
```

クローンとログは残る。要らなければ `~/.local/share/tansaku` と `~/Library/Logs/Tansaku` を消す。
