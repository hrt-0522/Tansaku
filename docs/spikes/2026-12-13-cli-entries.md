---
title: スパイク報告：CLI の道具の入口を見つける
kicker: CODE READING ASSISTANT · スパイク報告
lead: typer・click の命令と、pyproject.toml の [project.scripts] を入口にした。
numbered: true
meta:
  - [日付, 2026-12-13]
  - [Issue, '[#19](https://github.com/hrt-0522/code-reading-assistant/issues/19)']
  - [前の報告, '[上書きと Protocol の実装を候補にする](2026-12-13-dispatch.md)']
  - [コード, '[spikes/graph_index/](../../spikes/graph_index/README.md)']
---

## この文書について

ある日に確かめたことの記録。あとから書き換えない。

## 足したこと

| アダプター | 入口にするもの |
|---|---|
| CLI（typer・click） | `typer.Typer()` の値の `@app.command()`・`@app.callback()`。`@click.command()`・`@click.group()`、click の group の `@cli.command()` |
| project.scripts | `pyproject.toml` の `[project.scripts]` に書かれた関数（`パッケージ.モジュール:関数`） |

## 結果

| 対象 | 届かない関数（前） | 届かない関数（今） |
|---|---|---|
| full-stack-fastapi-template（リポジトリの根から。関数 143） | 9 | **0** |
| FastAPI のリポジトリ全体（関数 6,482） | 259 | 174 |

FastAPI のリポジトリでは、`scripts/` の typer の命令と、`fastapi.cli.main`（`[project.scripts]` の `fastapi`）が入口になった。

## 分かったこと

1. **見本の 2 つで、入口の種類は 8 つになった**（FastAPI のルート・pytest・`__main__`・alembic・ライブラリの公開の API・typer・click・project.scripts）。どれも決まった手順で見つけられた
2. **アダプターには、ファイルを読むもの（pyproject.toml）もある**。読む役が Python のファイルだけを渡すのでは足りない。アダプターの口に、リポジトリの根（か、設定のファイルの事実）を渡す形を基本設計で決める
