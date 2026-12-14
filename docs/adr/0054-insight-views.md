---
title: AI の解説は JSON を正本にし、表の形で読むビューを DuckDB に足す
kicker: ADR 0054
lead: 解説は今までどおり insights の JSON に 1 つで持つ。章・ステップ・つまずく所などは、JSON から取り出すビューで表として見せる。二重に持たないので食い違わない。
meta: 2026-12-14・Issue #208
---

## 背景

AI の解説は `insights` の `payload` 列に、JSON の文字列のまま入っている（ADR 0044）。
DuckDB の画面（`duckdb -ui`）で開いても、章のステップやつまずく所が 1 つの長い文字列で、読みにくい。SQL でも引きにくい。
ユーザーは、DuckDB で中身を直接見て、SQL を学びたいと言っている。

## 決めたこと

- 正本は今の `insights` の JSON のまま。作り直すかどうか（指紋）もこれまでどおり
- よく引く項目は、JSON から取り出すビューで表の形にする。ビューは置き場を開いたときに作り直す（`CREATE OR REPLACE VIEW`）
  - 章：`insight_chapters`・`insight_chapter_steps`・`insight_chapter_terms`・`insight_chapter_pitfalls`・`insight_chapter_questions`
  - 第 0〜2 章：`insight_book`・`insight_use_cases`・`insight_glossary`・`insight_stack`・`insight_data`
  - そのほか：`insight_modules`・`insight_overview`
- 配列の項目は 1 つ 1 行にし、並びの番号 `n`（1 から）を付ける
- ステップの行で関数が分かるように、章の解説を残すとき、章の題（`title`）と各ステップの関数（`node_id`）も JSON に入れる。前に残した解説には、頼み直さずに足す

## 選ばなかったもの

- **項目ごとの表（子テーブル）に書き分ける**：書くたびに JSON と表の両方をそろえる必要があり、食い違いの元になる。読むためだけならビューで足りる
- **JSON をやめて、すべて列にする**：AI に頼む形（JSON Schema）と、確かめる決まりが JSON の形で決まっている。形を変えるたびに表の作り直しが要る
- **ファイル（Markdown など）に書き出す**：ユーザーは置き場そのものを見たいと言った
