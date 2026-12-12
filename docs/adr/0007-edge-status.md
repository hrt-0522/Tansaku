---
title: ADR 0007：つながりに 4 つの状態と理由を持たせる
status: accepted
date: 2026-12-13
---

## 背景

抜けを出さないには、結べなかった呼び出しを捨てられない。結べたものと、結べないもの、外のもの、候補を見分ける必要がある。

## 決めたこと

- つながりの状態は resolved（中に結べた）・candidate（候補まで絞れた）・unresolved（結べない）・external（リポジトリの外）の 4 つ
- candidate と unresolved には理由（getattr・dict_dispatch・override・protocol・attribute・parameter など）を付ける
- 流れには、どの状態のつながりも出す。印で見分けられるようにする

## 選ばなかったもの

- 結べないものを捨てる
- 結べたか結べないかの 2 つだけにする（候補と外が見分けられない）

## 理由

スパイクで、結べないものの理由を数えられ、どこを直せば効くかが分かった。LLM に回すものを unresolved だけに絞れる（[スパイク報告：コードの地図](../spikes/2026-12-12-graph-index.md)）。

## 影響

LLM の候補（7.8 節）は candidate と別の印（LLM が付けたもの）にする。データの形の文書で、状態と理由の一覧を決める。

## 出典

- [スパイク報告：コードの地図](../spikes/2026-12-12-graph-index.md)
- [要件定義書](../product/requirements.md) 7.2・7.8 節
