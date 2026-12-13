---
title: ADR 0027：製品の名前を Tansaku（探索）にする
status: accepted
date: 2026-12-13
---

## 背景

製品の名前は未決（要件定義書 U-08）で、仮に「Code Reading Assistant」、パッケージは `code_reading_assistant`、コマンドは `cra` と呼んでいた。配る前に名前を決め、パッケージとコマンドをそろえたい。

## 決めたこと

- 製品の名前は **Tansaku（探索）**。本人が候補（Wayfinder・Codetrail・Tansaku・Lantern）から選んだ
- パッケージ（PyPI の名前と import の名前）は `tansaku`。コードは `src/tansaku/`
- コマンドは `tansaku`。環境変数は `TANSAKU_CACHE_DIR`、地図の置き場の既定は `~/.cache/tansaku`
- 書いた ADR とスパイク報告の中の古い名前は、記録なので替えない

## 選ばなかったもの

- コマンドを `tsk` にする：PyPI で使われている。The Sleuth Kit の略としても広く知られている
- 今の `cra` のまま：製品の名前と結びつかない
- GitHub のリポジトリの名前も今替える：リンクが変わるので、別に決める

## 理由

2026-12-13 に名前の被りを確かめた。PyPI・npm・Homebrew に `tansaku` は無く、VS Code の拡張も 0 件。GitHub には `tansaku` という利用者と、`ninoseki/tansaku`（ディレクトリ探しの道具、★13）があるが、分野が違い、PyPI の名前とも重ならない。

## 影響

- `uv run cra` は `uv run tansaku` になる。古い置き場（`~/.cache/code-reading-assistant`）は使われなくなる
- U-08 に残るのはライセンスだけ

## 出典

- Issue #55・[要件定義書 U-08](../product/requirements.md#11-未決事項)
