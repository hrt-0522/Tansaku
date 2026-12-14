---
title: 設計判断の記録（ADR）
kicker: TANSAKU · 設計判断の記録
lead: なぜそう決めたかの記録。1 枚に 1 つの判断を書く。書いたら消さず、変えるときは新しい 1 枚を足す。
numbered: false
meta:
  - [関係する文書, '[文書の目次](../README.md)・[要件定義書](../product/requirements.md)']
---

## 書き方

Application Creator の ADR と同じ形にする。

- 設計の判断をしたら、その判断を入れる PR で 1 枚足す
- 置き場所は `docs/adr/NNNN-<短い英小文字の名前>.md`。番号は 0001 からの続き番号で、あとから振り直さない
- 前置きに `title`（`ADR NNNN：題`）・`status`・`date`（決めた日）を書く。`status` は proposed（案）・accepted（決めた）・superseded（置き換えた）のどれか。置き換えたら、古い方を superseded にして `superseded_by` に新しい番号を書く
- 見出しは 背景・決めたこと・選ばなかったもの・理由・影響 を、この順で 1 つずつ
- 出典（企画のチャット・Issue・PR・文書）を書く。記録に理由がなく、筋から考えたものは「推測」と書く
- 書いたら消さない。中身が変わったら、新しい 1 枚を足す
- この一覧に 1 行足す

## 一覧

| 番号 | 題 | 状態 | 決めた日 |
|---|---|---|---|
| [0001](0001-program-first.md) | プログラムが先、LLM は判断と言葉だけ | 決めた | 2026-12-13 |
| [0002](0002-code-map-is-source-of-truth.md) | 静的解析のコードの地図を正本にする | 決めた | 2026-12-13 |
| [0003](0003-hexagonal-architecture.md) | このシステムをポートとアダプターの形で作る | 決めた | 2026-12-13 |
| [0004](0004-python-first.md) | 最初の版は Python だけ | 決めた | 2026-12-13 |
| [0005](0005-tree-sitter-parser.md) | 読む道具は tree-sitter にする | 決めた | 2026-12-13 |
| [0006](0006-own-deterministic-resolver.md) | 呼び出しを結ぶのは自前の決まった手順にする | 決めた | 2026-12-13 |
| [0007](0007-edge-status.md) | つながりに 4 つの状態と理由を持たせる | 決めた | 2026-12-13 |
| [0008](0008-program-candidates-first.md) | 候補はまずプログラムで出し、LLM はその先だけ | 決めた | 2026-12-13 |
| [0009](0009-framework-adapters.md) | 入口と DI はフレームワークのアダプターに置く | 決めた | 2026-12-13 |
| [0010](0010-coverage-with-module-loading.md) | 抜けの検査は Python の読み込みの動きを含める | 決めた | 2026-12-13 |
| [0011](0011-duckdb-graph-store.md) | 地図の置き場は DuckDB。流れは再帰 CTE で追う | 決めた | 2026-12-13 |
| [0012](0012-source-roots.md) | モジュールの名前の根はプロジェクトの印で決める | 決めた | 2026-12-13 |
| [0013](0013-features-by-program-and-llm.md) | 機能はプログラムが見つけた入口を LLM がまとめて名付ける | 決めた（LLM を使わないときのまとめ方は 0037 で置き換えた） | 2026-12-13 |
| [0014](0014-zoom-levels.md) | 流れを 3 つの段で絞って見せる | 決めた | 2026-12-13 |
| [0015](0015-client-server.md) | クライアントとサーバーを分け、入口は同じ操作を呼ぶ | 決めた | 2026-12-13 |
| [0016](0016-local-distribution-and-llm-auth.md) | 手元の道具として配り、LLM は Agent SDK で、認証を段で分ける | 決めた | 2026-12-13 |
| [0017](0017-ci-by-scene.md) | CI を場面で分ける | 決めた | 2026-12-13 |
| [0018](0018-pinned-sample-repos.md) | 評価は見本のリポジトリをコミットで固定して比べる | 決めた | 2026-12-13 |
| [0019](0019-no-real-llm-in-ci.md) | CI では本物の LLM を呼ばない | 決めた | 2026-12-13 |
| [0020](0020-safe-fetch.md) | 取り込みで対象のコードが動かないように git を使う | 決めた | 2026-12-13 |
| [0021](0021-pr-rules-on-every-pr.md) | PR の決まりの検査は文書だけの PR でも回す | 決めた | 2026-12-13 |
| [0022](0022-automerge-by-workflow-run.md) | 自動マージはチェックが終わるたびに自前の手順で決める | 決めた | 2026-12-13 |
| [0023](0023-llm-edges-are-candidates.md) | LLM が足したつながりは、確からしさ付きの候補にだけする | 決めた | 2026-12-13 |
| [0024](0024-reach-using-key.md) | 置き場でたどるときは USING KEY で点ごとに 1 行だけ持つ | 決めた | 2026-12-13 |
| [0025](0025-project-prefix-on-collision.md) | 名前がぶつかるプロジェクトのモジュールに、プロジェクトの場所を付ける | 決めた | 2026-12-13 |
| [0026](0026-map-cache-by-content.md) | 地図を DuckDB に残し、中身の指紋が同じなら使い回す | 決めた | 2026-12-13 |
| [0027](0027-name-tansaku.md) | 製品の名前を Tansaku（探索）にする | 決めた | 2026-12-13 |
| [0028](0028-fewer-actions-minutes.md) | Actions のジョブをまとめ、落ちたときの自動マージを動かさない | 決めた | 2026-12-13 |
| [0029](0029-leak-check.md) | 秘密の値と個人のメールアドレスを PR で検査する | 決めた | 2026-12-13 |
| [0030](0030-quiz-and-compare-from-map.md) | 問題と比較は地図からプログラムが作り、LLM は言い換えと説明だけ | 決めた | 2026-12-13 |
| [0031](0031-reading-roadmap-from-map.md) | 読み方のロードマップは地図の数字からプログラムが選び、段ごとに上限で絞る | 決めた | 2026-12-13 |
| [0032](0032-views-in-left-pane.md) | Web の画面は左に「見方」を並べ、ロードマップを一番上に置く | 決めた | 2026-12-13 |
| [0033](0033-web-client-tech.md) | Web の画面は TypeScript・React・Vite で作り、サーバーが配る | 決めた | 2026-12-13 |
| [0034](0034-llm-credentials.md) | LLM の認証は Tansaku 用に発行したものを画面から入れ、キーチェーンに残す | 決めた | 2026-12-13 |
| [0035](0035-chat-from-map.md) | 画面の中のチャットは、今見ているものを添えて、地図への問い合わせだけから答える | 決めた | 2026-12-13 |
| [0036](0036-redefinition-node-ids.md) | 同じ名前で定義し直した関数は行で区別し、最初の定義から結ぶ | 決めた | 2026-12-13 |
| [0037](0037-features-and-layers-without-llm.md) | LLM を使わない機能は入口のモジュールでまとめ、層はモジュールの名前で分ける | 決めた | 2026-12-13 |
| [0038](0038-entry-io-from-map.md) | 入口の入出力と依存は地図から数え、外のつながりに指す名前を残す | 決めた | 2026-12-13 |
| [0039](0039-macos-launchagent.md) | MacBook では launchd の LaunchAgent で常駐させ、動かす専用のクローンを main に合わせる | 決めた | 2026-12-14 |
| [0041](0041-predict-then-check.md) | 読む練習は「自分で予想して書く → 地図で確かめる」で進め、答えは地図からプログラムが出す | 決めた | 2026-12-13 |
| [0040](0040-agent-sdk-without-builtin-tools.md) | チャットの Agent SDK は、組み込みの道具も手元の設定も持たせず、地図の道具だけで動かす | 決めた | 2026-12-14 |
| [0041](0041-workspace-copy.md) | 取り込み元をワークスペースにコピーしてから読み、Git の URL も受ける | 決めた | 2026-12-14 |
| [0042](0042-guide-screen-and-source-view.md) | 地図を開いたら読み方のガイドを出し、ソースは画面に見せる（LLM には送らない） | 決めた | 2026-12-14 |
| [0043](0043-data-dir-in-duckdb.md) | データを 1 つの置き場にまとめ、開いた地図の一覧も DuckDB に残す | 決めた | 2026-12-14 |
| [0044](0044-architect-agent-behind-the-guide.md) | ガイドの解説は裏で動く設計読み役が作る。流れと照らし合わせはプログラム、LLM は言葉にするだけ | 決めた | 2026-12-14 |
| [0045](0045-code-editor-and-layer-graph.md) | コードを行き来して読むエディターの見方を足し、層の依存を向きつきの図で見せる | 決めた | 2026-12-14 |
| [0046](0046-folder-picker-via-server.md) | 手元のフォルダは、サーバーに一覧を聞いて画面の中で選ぶ | 決めた | 2026-12-14 |
| [0047](0047-native-folder-dialog-on-mac.md) | Mac で動くときは、「フォルダを選ぶ」で Finder の選択の窓を出す | 決めた | 2026-12-14 |
| [0048](0048-inside-defs-on-demand.md) | 関数・クラスの中身は、ファイルを開いたときにプログラムで取り出し、畳んで見せる | 決めた | 2026-12-14 |
| [0049](0049-roadmap-as-textbook.md) | ロードマップを、リポジトリごとの章立ての教科書にする。章と歩みはプログラムが決め、届く関数を全部 1 回は説明する | 決めた | 2026-12-14 |
| [0050](0050-roadmap-first-nav.md) | 左の欄はロードマップを主役にし、資料を一段下げる | 決めた | 2026-12-14 |
| [0051](0051-layer-diagram-lanes.md) | 層の依存の図は、層を積んでレーンで線を通す | 決めた | 2026-12-14 |
| [0052](0052-defer-update-while-busy.md) | 解説を作っているあいだは、常駐サーバーの更新を待つ | 決めた | 2026-12-14 |
| [0053](0053-delete-repository.md) | 読み込んだリポジトリは、Tansaku が持つものをまとめて消せる | 決めた | 2026-12-14 |
| [0054](0054-insight-views.md) | AI の解説は JSON を正本にし、表の形で読むビューを DuckDB に足す | 決めた | 2026-12-14 |
| [0055](0055-remember-reads.md) | 章を開くたびに同じものを作り直さず、地図ごと・ファイルの更新ごとに覚える | 決めた | 2026-12-14 |
| [0056](0056-desktop-and-engine.md) | アプリ（Tansaku Desktop）と裏のサーバー（Tansaku Engine）に分け、アプリが Engine を起こす | 決めた | 2026-12-14 |

## 企画とスパイクの判断との対応

2026-12-12 の企画のチャットで合意した方向と、スパイク（[docs/spikes/](../spikes/README.md)）で分かった判断は、上の ADR に書いた。

| 判断 | ADR |
|---|---|
| プログラムが先 | [0001](0001-program-first.md) |
| コードの地図を正本にする | [0002](0002-code-map-is-source-of-truth.md) |
| ポートとアダプターで作る | [0003](0003-hexagonal-architecture.md) |
| 最初の版は Python だけ | [0004](0004-python-first.md) |
| 読む道具は tree-sitter | [0005](0005-tree-sitter-parser.md) |
| 結ぶのは自前の決まった手順・型を書いた引数は型を保つ | [0006](0006-own-deterministic-resolver.md) |
| つながりに状態と理由を持つ・結べない呼び出しを残す | [0007](0007-edge-status.md) |
| 候補はまずプログラムで出す | [0008](0008-program-candidates-first.md) |
| フレームワークはアダプターに分ける・DI と入口はアダプター | [0009](0009-framework-adapters.md) |
| 抜けの検査は読み込みの動きを含める | [0010](0010-coverage-with-module-loading.md) |
| 地図の置き場は DuckDB・流れは再帰 CTE | [0011](0011-duckdb-graph-store.md) |
| 名前の根はプロジェクトの印で決める | [0012](0012-source-roots.md) |
| 機能はプログラムと LLM で作る | [0013](0013-features-by-program-and-llm.md) |
| 情報を段で絞る | [0014](0014-zoom-levels.md) |
| クライアントとサーバーを分ける | [0015](0015-client-server.md) |
| 手元で動かす道具として配る・LLM は Agent SDK で認証を段で分ける | [0016](0016-local-distribution-and-llm-auth.md) |
| CI を場面で分ける | [0017](0017-ci-by-scene.md) |
