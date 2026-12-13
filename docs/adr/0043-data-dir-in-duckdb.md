---
title: ADR 0043：データを 1 つの置き場にまとめ、開いた地図の一覧も DuckDB に残す
status: accepted
date: 2026-12-14
---

## 背景

地図は `~/.cache/tansaku/maps.duckdb`、ワークスペース（ADR 0041）は `~/.cache/tansaku/workspaces/` にあり、開いた地図の一覧はサーバーのメモリにしか無かった。サーバーを立て直すと一覧が消え、画面は `POST /api/maps` をし直す必要があった。置き場は「キャッシュ」の名前で、リポジトリの外の隠しフォルダにあるので、どこに何があるかも見えにくい。

## 決めたこと

- データは 1 つの置き場にまとめる。中身は `maps.duckdb`（地図と、開いた地図の一覧）と `workspaces/`
- 置き場はプログラムが決める：`--data-dir` → `TANSAKU_DATA_DIR` →（前の名前の）`TANSAKU_CACHE_DIR` → ソース（git のクローン）から動かしているならリポジトリの `data/` → `~/.local/share/tansaku/data`。リポジトリの `data/` は `.gitignore` に入れる
- 正本はサーバーの裏の DuckDB 1 つ。開いた地図の一覧は表 `sources`（id・ワークスペースの場所・出どころ・地図の鍵・数・最後に作った時）に持つ。サーバーは一覧と地図をここから読み戻す。画面と CLI は API（か composition）を通してだけ読む
- 前の置き場 `~/.cache/tansaku` に `maps.duckdb`・`workspaces/` があり、新しい置き場に無ければ、最初に動いたときに移す（上書きしない）
- Mac の常駐サーバーは、`install` を動かした開発用のクローンの `data/` を使う（plist の `TANSAKU_DATA_DIR`）。CLI と画面が同じ地図を見る

## 選ばなかったもの

- JSON のファイルにも書き出す：本人と相談し、DuckDB で読み返せれば足りると決めた。正本が 2 つになると食い違う
- 一覧だけ別のファイル（SQLite・JSON）に持つ：地図と一覧が別々に壊れうる。DuckDB にはもう同じ鍵の地図があり、1 つのファイルで足りる
- `~/.cache` に置いたまま：Mac は `~/.cache` を消さないが、キャッシュの名前の場所に正本を置くと、消してよいものに見える

## 理由

地図も一覧も 1 つの DuckDB にあれば、サーバーを立て直しても Mac を再起動しても同じ答えを返せる。置き場がリポジトリの `data/` にあれば、使う人がどこに何があるかを見られる。

## 影響

- `GET /api/maps` は置き場の記録を新しい順に返し、`updated_at` を足す。`GET /api/maps/{id}` などは、メモリに無ければ置き場から読み戻す
- `--no-cache` のときは何も残さない（今まで通り）
- 開発用のクローンを消すと、データも消える。消したくなければ `TANSAKU_DATA_DIR` でほかに置く

## 出典

- Issue #106・[データの形](../design/data.md)・[API](../design/api.md)・[運用の手順](../operations/runbook.md)・[ADR 0026](0026-map-cache-by-content.md)・[ADR 0041](0041-workspace-copy.md)
