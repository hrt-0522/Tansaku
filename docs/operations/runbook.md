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
| データ（地図・開いた地図の一覧・ワークスペース） | 開発用のクローンの `data/`（`maps.duckdb` と `workspaces/`。plist の `TANSAKU_DATA_DIR`。[ADR 0043](../adr/0043-data-dir-in-duckdb.md)）。ワークスペースは全体 10 GiB まで、超えたら古いものから消す。消しても次の取り込みで作り直す |

- サーバー：ログインで起動し、落ちたら 10 秒おいて起き直す（`KeepAlive`）
- 更新：5 分おきに `origin/main` を確かめ、進んでいれば取り込み（`git reset --hard`）、Python の依存と画面を作り直し、サーバーを起き直させる。作るのが落ちたら、動いているサーバーはそのままにし、次の回にやり直す。サーバーが AI の解説を作っているあいだ（`/api/health` の `busy`）は、取り込みも次の回に回す。待ち始めてから 60 分を過ぎたら、走っていても更新する（[ADR 0052](../adr/0052-defer-update-while-busy.md)）
- plist には PATH しか入れない。LLM の認証はキーチェーンに残す（[ADR 0034](../adr/0034-llm-credentials.md)）

## 2. 入れる

開発用のクローンで、次を 1 回動かす（何度動かしてもやり直せる）。

```sh
uv run --project tools/macos_service tansaku-service install
```

要るもの：`uv`・`git`・`npm`（`node`）。動かす専用のクローンの更新は、`git` の認証（キーチェーン）をそのまま使う。画面から読む非公開のリポジトリは、それとは別に、画面の設定で入れた Git の鍵を使う（手元の git の設定は読まない。[ADR 0041](../adr/0041-workspace-copy.md)）。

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
| main を入れたのに変わらない | `update.log` の「落ちた」を読む。「次の回に回した」なら、AI の解説を作り終えるのを待っている。すぐ取り込むなら `launchctl kickstart gui/$(id -u)/dev.tansaku.update` |
| URL から取り込めない | 画面の誤りの文を見る。`git_auth_failed` なら設定で Git の鍵を入れる。ssh の URL はエージェントの鍵を使うので、LaunchAgent から使えないときは https の URL と鍵にする |
| 8780 が使われている | `lsof -iTCP:8780 -sTCP:LISTEN` で何が使っているかを見る |
| plist やクローンが壊れた | `install` をもう一度動かす |
| `install` の最後に「Bootstrap failed: 5: Input/output error」 | 前のものを launchd が外し終える前に読み込もうとした。`install` は間を空けて 5 回までやり直す。それでも落ちたら少し待って `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/dev.tansaku.server.plist`（`dev.tansaku.update.plist` も） |
| データの置き場を変えた・plist に `TANSAKU_DATA_DIR` が無い | 開発用のクローンで `install` をもう一度動かす（plist は `install` のときだけ書く） |

## 5. 外す

```sh
uv run --project tools/macos_service tansaku-service uninstall
```

クローンとログは残る。要らなければ `~/.local/share/tansaku` と `~/Library/Logs/Tansaku` を消す。

## 6. Tansaku Desktop に移る（ADR 0056）

Desktop を開くと、Engine が裏で起きる。常駐サーバーは要らなくなる。

1. 開発用のクローンで .app を作る（[入口ごと：Desktop](../design/clients/desktop.md)）

   ```sh
   uv run --project tools/desktop_build desktop-build build     # 画面・Engine・.app を作り、Engine が答えるかを確かめる
   uv run --project tools/desktop_build desktop-build install   # /Applications/Tansaku.app に入れる
   ```

2. 常駐サーバーを外す（[5. 外す](#5-外す)）。同じデータを 2 つの Tansaku で開くと書けないため
3. データを Desktop の置き場に写す（1 回だけ。Desktop の置き場が空のときに）

   ```sh
   mkdir -p ~/Library/Application\ Support/Tansaku
   cp -R data/maps.duckdb data/workspaces ~/Library/Application\ Support/Tansaku/
   ```

   ワークスペースの場所は `maps.duckdb` の記録に入っている。写したあと、前の場所を消すと、そのリポジトリは開いたときに読み込み直す

4. `/Applications/Tansaku.app` を開く。LLM の認証（キーチェーン）は前のものをそのまま使う

| 困りごと | すること |
|---|---|
| 「ほかの Tansaku が同じデータを使っています」 | 常駐サーバーか、`tansaku engine` を手で立てたものが残っている。`cat ~/Library/Application\ Support/Tansaku/engine.json` の `pid` を止める |
| 「準備が終わりませんでした」 | ターミナルから `/Applications/Tansaku.app/Contents/MacOS/tansaku-desktop` を開き、Engine の出す誤りを見る |
| 開けない（開発元を確かめられない） | 自分で作った .app はその場の署名なので、ほかの Mac には配れない（Issue #229） |
