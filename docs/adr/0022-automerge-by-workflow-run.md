---
title: ADR 0022：自動マージはチェックが終わるたびに自前の手順で決める
status: accepted
date: 2026-12-13
---

## 背景

CI が全部通った PR を、人の手を介さずに squash で main に入れたい（開発の約束・C-09）。GitHub の「auto-merge」は、リポジトリの設定と、必須のチェックを決めるブランチの保護が要る。文書だけの PR では ci が動かないので、必須のチェックを 1 つの組に決められない。

## 決めたこと

- ci か pr-rules が PR で終わるたびに（workflow_run）、自前の手順（`tools/pr_rules/automerge.py`）が head のチェックを見てマージを決める
- 要るチェックは PR の中身で変える。文書だけなら pr-rules と docs-freshness。コードを変えたら ci の `projects` も待つ（ci の paths-ignore と同じ分け方）
- 落ちたチェックがあるとき・下書きのときはマージしない。走っているチェックがあれば次の終わりを待つ
- マージしたらブランチを消す。GITHUB_TOKEN のマージでは main の push の CI が動かないので、コードを変えた PR のあとは ci を workflow_dispatch で動かす

## 選ばなかったもの

- GitHub の auto-merge とブランチの保護：文書だけの PR とコードの PR で必須のチェックが違い、設定で表しにくい。設定はリポジトリの外にあり、PR で見られない
- Claude が手で API を呼んでマージし続ける：人の手ではないが、仕組みとして残らない。あとから入る人と道具が同じ決まりで動けない

## 理由

マージの決まりをコードにして単体テストを付ければ、PR で見られて、変えるときも PR で残る（ADR 0001 の筋）。

## 影響

- workflow_run は main にある workflow の定義で動くので、この仕組みが効くのはマージした次の PR から
- PAT を使わないので、マージのコミットを起点に動く workflow は無い。要るものは automerge.yml から動かす

## 出典

- Issue #36・[開発の約束](../development/contributing.md)
