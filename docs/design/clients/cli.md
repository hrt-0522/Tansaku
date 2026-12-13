---
title: 入口ごと：CLI
kicker: CODE READING ASSISTANT · CLI
lead: 手元のフォルダから地図を作り、数・入口・流れ・届かない関数を出す。読むだけで、対象のコードは動かさない。
numbered: true
meta:
  - [型, 詳細設計（入口ごと）]
  - [関係する文書, '[全体の動き](../overview.md)・[データの形](../data.md)']
  - [コード, '`src/code_reading_assistant/entrypoints/cli/main.py`']
---

## 1. 使い方

```sh
uv run cra map <フォルダ>                     # 地図の数（点・呼び出しの状態ごと・入口・届かない関数）
uv run cra entries <フォルダ>                 # 入口の一覧
uv run cra flow <フォルダ> <入口の点の id>     # 入口からの流れ（--depth で深さの上限）
uv run cra unreachable <フォルダ>             # どの入口からも届かない関数と手がかり
```

どのコマンドも `--json` で JSON を出す。

地図は `maps.duckdb` に残し、読むファイルの中身が同じなら作り直さず使い回す（[ADR 0026](../../adr/0026-map-cache-by-content.md)）。場所は `--cache-dir`、無ければ環境変数 `CRA_CACHE_DIR`、無ければ `~/.cache/code-reading-assistant`。`--no-cache` で残さず毎回作る。

## 2. 流れの出し方

- 入口から、calls・depends・references・decorated_by のつながりでたどる（`application/usecases/flow.py`）
- 届いた点から出るつながりを全部出す。結べない（unresolved）・外（external）のつながりも捨てず、元の書き方と理由を付ける
- 並びは（深さ・出る点・行・指す点）の順で、いつも同じ
- 字下げは深さを表す。resolved でないつながりには `[状態 理由]` の印を付ける

## 3. 終わりの番号

| 番号 | 意味 |
|---|---|
| 0 | 出せた |
| 2 | 入口の点が地図に無い |

## 4. まだ無いもの

- 段（ズームの段）での絞り込みと、ログ・ユーティリティを畳むこと（ADR 0014）
- 古い地図の掃除（今は残り続ける）
- Git の URL を受けること（今は手元のフォルダだけ）
