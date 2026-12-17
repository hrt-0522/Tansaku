---
title: チャットと自動解説の送信先を選び、Codex は同梱 SDK から使う
kicker: ADR 0071
lead: Claude Opus 5.5 を既定に保ち、同じ範囲の地図照会とソース送信許可で Codex を使えるようにする。
meta: 2026-12-17・Issue #295
---

## 背景

[ADR 0040](0040-agent-sdk-without-builtin-tools.md) の制限はどちらの送信先でも必要になる。Codex の read-only はファイル読み取りを許す。シェルを無効にしても、通常のモデル定義には apply_patch が残る。設定やログインを普段の開発環境と共有すると、個人の MCP や別の課金方法も入り得る。

## 決めたこと

- 選択は Engine のデータ領域に保存する。未選択は Claude。Claude の既存の鍵・同意・解説はそのまま使う。Codex の同意・モジュール・全体像・章とその続きを別のリポジトリ鍵で引き、古い解説の表示も分ける。切替時は画面を読み直す。古い送信先での要求は拒否する。ログイン、チャット、解説、自動再開待ちの間は切替を断る。
- [公式 Python SDK](https://pypi.org/project/openai-codex/0.178.0/) と付属の openai-codex-cli-bin を 0.178.0 に固定する。SDK の CodexClient が App Server を stdio で起動する。CLI の exec はユーザー設定を無視できるが、認証・承認の扱いと構造化ターンを SDK で統一する。外部 CLI は探さない。
- 認証領域は Engine のデータ領域の codex。通常の ~/.codex から移さない。SDK の account/read で chatgpt のみを許可し、各要求でも再確認する。ログインボタンでのみ SDK に chatgpt の認証を頼む。認証画面は https の auth.openai.com だけを開く。URL・アカウント情報・子プロセスの例外文を UI やログに出さない。別の送信先や API キーへ切り替えない。
- SDK の env は親環境に追加されるため、launch_args_override で env -i を指定し、同梱パスを絶対指定する。作業場所と HOME は毎回一時領域に作り、作業場所は空にする。専用領域に設定・フック・個人スキル等があれば止める。システムの /etc/codex/config.toml がある環境ではログイン開始とモデル利用を許可しない。
- 読み取り専用、承認 never、SDK の承認要求も拒否する。シェル、ファイル編集、画像、Web、MCP、アプリ、プラグイン、スキル、メモリ、他エージェント等を無効にし、編集機能を含まない `gpt-6.2-sol` のモデル定義を渡す。作業場所・モデル・指示元・権限・一時スレッドを照合する。
- [ChatGPT のモデル一覧](https://learn.chatgpt.com/docs/models)を提供状況の参照先とする。CLI の同梱カタログにあることを確認し、送信モデルを `gpt-6.2-sol` に固定する。標準の定義には unified_exec、apply_patch、追加の検索などが含まれるため、既定の道具を継承しない。カタログ、スレッド、各ターンに同じ ID を指定する。開始応答のモデルが違えば質問を送らない。途中で SDK が `model/rerouted` を通知した場合も回答を破棄して終了し、別モデルへの再送はしない。
- モデルは JSON で最終結果か地図の照会を返す。その要求に渡された ToolSpec の名前と引数を検証してサーバー内で実行する。本文の許可があるときだけ既存の read_source とその上限を使う。構造化結果を JSON Schema と既存の解説の検査に通す。ターン失敗、想定外の項目、形の違いは失敗として扱う。
- 認証確認は 10 秒、ログインと各生成は 180 秒。チャットは 12 ターン、解説は既存の上限か 16 の小さい方。解説の同時実行は 1 ジョブあたり 2 件まで。質問・照会結果の合計と各最終出力はそれぞれ 512,000 バイトまで。

## 確認と影響

[SDK の案内](https://developers.openai.com/codex/sdk/)と配布パッケージの説明・型定義を参照先とする。更新時は付属 CLI の login、exec、app-server の help と SDK の API を確認する。空の認証領域とローカルの模擬応答で、生成要求の tools と指示を点検する。今回の模擬送信ではリクエスト本文の model が `gpt-6.2-sol`、出力は strict な JSON Schema だった。対話用 message_user のみが残り、スキル一覧は無く、外部操作の道具は無かった。対話の要求にも承認を与えない。実アカウントのプランやモデルの利用可否は未検証。

サイズは増えるが、別途 CLI の導入が不要で、確認した組み合わせを配布できる。[Desktop の検査](../design/clients/desktop.md)と[操作手順](../operations/ai-provider.md)を参照。

生成の時間制限だけは [ADR 0073](0073-codex-idle-timeout.md) で変更した。

自動解説の同時実行数と混雑時の扱いは [ADR 0074](0074-codex-adaptive-parallelism.md) で変更した。
