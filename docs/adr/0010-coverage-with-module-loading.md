---
title: ADR 0010：抜けの検査は Python の読み込みの動きを含める
status: accepted
date: 2026-12-13
---

## 背景

どの入口からも届かない関数を出すとき、呼び出しだけをたどると、モジュールの直下で使われる関数（`FastAPI(generate_unique_id_function=f)` の f）を誤って出す。

## 決めたこと

- 関数が動けば、その関数のモジュールの直下のコードも動いたとみなす
- モジュールを import すると、そのモジュールも読み込まれたとみなす（関数を import しただけでは、関数は動かない）
- `__init__` が動けば、そのクラスの値ができたとみなし、特別なメソッド（`__eq__` など）へたどる
- 届かない関数には、決まった手順で手がかり（external_decorator・no_inbound・only_from_unreached）を付ける

## 選ばなかったもの

- 呼び出しのつながりだけをたどる

## 理由

含めないと、使われている関数を「届かない」と出していた（[スパイク報告：コードの地図](../spikes/2026-12-12-graph-index.md)・[スパイク報告：フレームワーク](../spikes/2026-12-13-framework-adapters.md)）。

## 影響

流れ（trace）と抜けの検査（coverage）で、たどるつながりが少し違う。データの形の文書に両方を書く。

## 出典

- [スパイク報告：コードの地図](../spikes/2026-12-12-graph-index.md)
- [スパイク報告：フレームワーク](../spikes/2026-12-13-framework-adapters.md)
- [要件定義書](../product/requirements.md) 7.7 節
