---
title: ADR 0034：LLM の認証は Tansaku 用に発行したものを画面から入れ、キーチェーンに残す
status: accepted
date: 2026-12-13
---

## 背景

LLM はサーバーから Claude Agent SDK で呼ぶ（[ADR 0016](0016-local-distribution-and-llm-auth.md)）。何もしないと、SDK は手元の Claude のログインをそのまま使う。本人は、OS や手元のログインを流用せず、Tansaku 用に別に発行したものを画面から入れて使いたい。API キーでも動くようにしたい（2026-12-13）。

## 決めたこと

- 認証は 2 つから選ぶ
  - セットアップトークン：`claude setup-token` で発行した長く使える OAuth のトークン。SDK には `CLAUDE_CODE_OAUTH_TOKEN` で渡す。本人のサブスクリプションで動くので、本人の Mac だけで使う段に限る
  - API キー：Claude Console で発行したもの。SDK には `ANTHROPIC_API_KEY` で渡す。ほかの人に配る段はこちら
- 認証の口（ポート）`CredentialStore` を作り、保存のしかたを差し替えられるようにする。既定は OS のキーチェーン（`keyring`）。テストでは手元の偽物を使う
- 値は平文のファイルに置かない。地図・ログ・画面・エラーの文には末尾 4 文字だけ出す
- SDK を呼ぶときだけ、子のプロセスの環境に入れる。サーバーの環境変数には入れない。手元のログインに落ちないように、どちらも無いときは LLM を使わない
- 画面から入れた値はサーバーに送ったあと、ブラウザに残さない。サーバーは 127.0.0.1 だけで待つ

## 選ばなかったもの

- 手元の Claude のログインを流用する：何に使われているかが見えず、本人が望まない
- 設定ファイルに平文で置く：漏れやすい

## 理由

本人の言葉。Anthropic の決まりでは、ほかの人が使う製品に claude.ai のログインを使わせない（[制約](../product/constraints.md) C-07・[Agent SDK の概要](https://code.claude.com/docs/en/agent-sdk/overview)。2026-12-13 に確かめた）。そのため、セットアップトークンは本人の段だけ、配る段は API キーにする。

## 影響

- `adapters/llm/` に SDK の呼び出しと認証の受け渡しを置く。キーチェーンの読み書きは別のアダプターにする
- 秘密の値の検査（[ADR 0029](0029-leak-check.md)）で、テストに本物の値が入らないようにする

## 出典

- このスレッドでの本人の言葉（2026-12-13）
- [Claude Code：長く使えるトークンを作る](https://code.claude.com/docs/en/authentication#generate-a-long-lived-token)（2026-12-13 に確かめた）
