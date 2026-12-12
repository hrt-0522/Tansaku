---
title: ADR 0011：地図の置き場は DuckDB。流れは再帰 CTE で追う
status: accepted
date: 2026-12-13
---

## 背景

地図を残し、入口からたどる置き場が要る。本人は DuckDB を学びたい。グラフのデータベース（Neo4j）や DuckPGQ もある。

## 決めたこと

- 置き場の口（GraphStore）の後ろに DuckDB を置く
- 表は nodes・edges・entry_points
- 流れと抜けの検査は再帰 CTE で追う。(点, 深さ) の UNION で最短の深さだけを持ち、深さに上限を付ける（輪があっても止まる）
- 書き込みは Arrow の表を通して一度に入れる

## 選ばなかったもの

- DuckPGQ（DuckDB 2.0.1 では PGQ の構文が通らなかった）
- Neo4j（サーバーが要る。手元で動かす道具に重い。口の後ろで替えられるようにはしておく）
- 道筋（path）を持つ再帰 CTE（ひし形の多い地図で組み合わせが増えて止まらない恐れ）

## 理由

入口 1 つの流れは、つながり 4 万本の地図で 20 ミリ秒以内。地図のファイルは 3.4 MB。Arrow を通すと executemany の 40 倍速い（[スパイク報告：コードの地図](../spikes/2026-12-12-graph-index.md)）。

## 影響

DuckPGQ は、DuckDB の新しい版で使えるようになったら比べ直す。地図の版（スキーマ）の付け方をデータの形で決める。

## 出典

- [スパイク報告：コードの地図](../spikes/2026-12-12-graph-index.md)
- [制約](../product/constraints.md) P-02
