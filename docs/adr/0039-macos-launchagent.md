---
title: ADR 0039：MacBook では launchd の LaunchAgent で常駐させ、動かす専用のクローンを main に合わせる
status: accepted
date: 2026-12-14
---

## 背景

サーバーと画面は分かれた（[ADR 0015](0015-client-server.md)・[ADR 0033](0033-web-client-tech.md)）。MacBook のログイン中ずっと画面を開ける形にしたい。落ちたら起き直し、ログを残し、main が進んだら人の手なしで新しい版にしたい。外には出さない。

## 決めたこと

- launchd の LaunchAgent を 2 つ入れる：サーバー（`RunAtLoad`・`KeepAlive`）と、5 分おきの更新（`StartInterval`）
- 開発用のクローンとは別の、動かす専用のクローン（`~/.local/share/tansaku/app`）から動かす。更新は `origin/main` に `reset --hard` し、作り直してから `launchctl kickstart -k` で起き直させる
- 最後に動かした sha をファイルに残す。作るのが落ちたら残さず、次の回にやり直す
- 番号は 8780。127.0.0.1 だけで待つ（`tansaku serve` のまま）。開発の 8765 とぶつけない
- plist には PATH しか書かない。秘密の値はキーチェーン（[ADR 0034](0034-llm-credentials.md)）
- 入れる・外す・様子・更新は `tools/macos_service/` の 1 つの道具にし、plist と手順の順番は単体テストで確かめる

## 選ばなかったもの

- 開発用のクローンからそのまま動かす：ブランチを切り替えると、動いているものが変わる
- GitHub の webhook で更新する：外から MacBook へ道を開けることになる
- Homebrew の services：Tansaku を formula にしていない。中身は同じ launchd
- 作ったものを置く場所を版ごとに分けて切り替える：今は 1 人で使うので、落ちたら前の版のまま待てば足りる

## 理由

- macOS で、ログインで起動し落ちたら起き直すのは launchd が受け持つ。足すものが無い
- 決まった手順（取り込み・作る・起き直す）はプログラムにする（要件定義書の原則）
