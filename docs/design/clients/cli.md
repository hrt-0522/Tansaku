---
title: 入口ごと：CLI
kicker: TANSAKU · CLI
lead: 手元のフォルダか Git の URL から地図を作り、数・入口・流れ・届かない関数・読み方のロードマップを出す。読むだけで、対象のコードは動かさない。
numbered: true
meta:
  - [型, 詳細設計（入口ごと）]
  - [関係する文書, '[全体の動き](../overview.md)・[データの形](../data.md)']
  - [コード, '`src/tansaku/entrypoints/cli/main.py`']
---

## 1. 使い方

```sh
uv run tansaku map <フォルダ>                     # 地図の数（点・呼び出しの状態ごと・入口・届かない関数）
uv run tansaku entries <フォルダ>                 # 入口の一覧
uv run tansaku flow <フォルダ> <入口の点の id>     # 入口からの流れ（--depth で深さの上限）
uv run tansaku unreachable <フォルダ>             # どの入口からも届かない関数と手がかり
uv run tansaku serve                              # サーバー（API と Web の画面）を 127.0.0.1:8765 で立てる
uv run tansaku engine --data-dir <置き場>          # Desktop・CLI・MCP が使う Engine を、空いている番号と合い言葉で立てる（ADR 0056）
uv run tansaku roadmap <フォルダ>                 # 読み方のロードマップ（何から・どの順で・どの粒度で）
uv run tansaku course <フォルダ> [--chapter f1]   # ロードマップの教科書（章の一覧か、1 章の歩み）
```

`<フォルダ>` の代わりに Git の URL（`https://`・`ssh://`・`git@ホスト:パス`）を渡せる。`--ref` でブランチ・タグ・40 文字のコミットを選ぶ。非公開のリポジトリは、画面の設定で入れた鍵（キーチェーン）か、ssh の鍵を使う。

取り込み元は、置き場の `workspaces/` にコピーしてから読む（[ADR 0041](../../adr/0041-workspace-copy.md)）。元のフォルダは書き換えない。`.gitignore` の対象・秘密らしいファイル・大きすぎるもの・バイナリ・リンクは入れない。取り込めなければ理由を stderr に出して `2` で終わる。

どのコマンドも `--json` で JSON を出す。

地図は `maps.duckdb` に残し、読むファイルの中身が同じなら作り直さず使い回す（[ADR 0026](../../adr/0026-map-cache-by-content.md)）。置き場は `--data-dir`、無ければ環境変数 `TANSAKU_DATA_DIR`、無ければリポジトリの `data/`（ソースから動かすとき。入れたものなら `~/.local/share/tansaku/data`）。前の名前の `--cache-dir`・`TANSAKU_CACHE_DIR` も受ける。前の置き場 `~/.cache/tansaku` に残っていれば最初に移す（[ADR 0043](../../adr/0043-data-dir-in-duckdb.md)）。`--no-cache` で残さず毎回作る。

## 2. 流れの出し方

- 入口から、calls・depends・references・decorated_by のつながりでたどる（`application/usecases/flow.py`）
- 届いた点から出るつながりを全部出す。結べない（unresolved）・外（external）のつながりも捨てず、元の書き方と理由を付ける
- 並びは（深さ・出る点・行・指す点）の順で、いつも同じ
- 字下げは深さを表す。resolved でないつながりには `[状態 理由]` の印を付ける

## 3. ロードマップの出し方

- 全体の形・代表の入口・中核のモジュール・共通の部品・確かめる の 5 段を、段ごとに「なぜ」「どう」と項目で出す。選び方は [ロードマップの設計](../roadmap.md)
- 上限で絞った数は「ほか N 件」で出す
- `course` は、章の一覧（何章あるか・各章の歩みの数・教科書で説明する関数の数）を出す。`--chapter` で 1 章の歩みを、深さの字下げつきで出す。説明済み・共通の部品・戻るの歩みには印を付ける（[教科書の設計](../course.md)）

## 4. 終わりの番号

| 番号 | 意味 |
|---|---|
| 0 | 出せた |
| 2 | 入口の点が地図に無い |

## 5. まだ無いもの

- 段（ズームの段）での絞り込みと、ログ・ユーティリティを畳むこと（ADR 0014）
- 古い地図の掃除（今は残り続ける）
- Git の URL を受けること（今は手元のフォルダだけ）
