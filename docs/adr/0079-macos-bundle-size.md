---
title: ADR 0079：macOS 版の展開容量は完成した .app の通常ファイルで比べる
status: accepted
date: 2026-12-18
---

## 背景

[Issue #325](https://github.com/hrt-0522/Tansaku/issues/325)。[Desktop と Engine](0056-desktop-and-engine.md) に [Codex](0071-codex-provider.md) と Claude の両 CLI を含めたまま、容量の内訳と重複を調べたい。

## 決めたこと

同じビルド条件と CPU の release 版 .app を対象にする。通常ファイルの論理バイト数をデバイスと inode の組ごとに一度だけ足し、MiB で示す。シンボリックリンクは除外する。同一内容の別ファイルや対象外 CPU の分は計上して場所を示す。配布ファイルの圧縮後の容量は別に記録する。

## 選ばなかったもの

ディスクの割当量、Linux の Engine 単体、圧縮ファイルのサイズを展開容量の基準にする方法。同じハッシュのファイルを一つにまとめて計上する方法。

## 理由

割当量はファイルシステムに、配布容量は圧縮条件に左右される。Engine 単体では Desktop 本体が漏れる。同じ内容の独立したコピーも同梱量に影響する。

## 影響

[計測手順](../design/clients/desktop.md)に従い、SHA・ツール版・アーキテクチャと一緒に結果を残す。埋め込まれたデータは格納先に帰属する。重複や対象外 CPU の検出だけでは除外を決めない。
