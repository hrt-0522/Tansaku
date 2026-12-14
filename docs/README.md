# 開発の文書

Tansaku そのものを作るための文書。置き方は Textbook Creator（`docs/README.md`）と同じにする。使い方の手引きは、最初の版を出すときに足す。

## 鮮度の決まり

文書は「いつ古くなるか」で分けて置く。

| 種類 | 置き場所 | いつ直すか |
| --- | --- | --- |
| 今を表す | [product/](product/requirements.md)、[architecture/](architecture/README.md)、[design/](design/README.md)、[development/](development/contributing.md)、[operations/](operations/README.md) | コードを変えた PR で一緒に直し、いつも最新にする（CI の「文書の鮮度」の検査が確かめる。[開発の約束](development/contributing.md#ある仕組み)）。経緯や「いつ決めたか」は書かず、ADR に任せる |
| 記録 | [adr/](adr/README.md)、[スパイク報告（spikes/）](spikes/README.md)、障害の振り返り（`operations/incidents/`。起きたら作る） | 書き足すだけ。決めたことが変わったら新しい ADR を足し、前の ADR は「置き換えた」にして残す |
| 時点の見通し | [product/roadmap/](product/roadmap/README.md)（日付の名前のファイル） | ある日付の時点で見た先の話。あとから書き換えない。新しい見通しは新しいファイルにし、一覧に「いまのバージョン」と、前のバージョンがどうなったかを書く |
| 進み具合 | [GitHub Issue](https://github.com/hrt-0522/code-reading-assistant/issues) | 残タスクは Issue だけで持つ。どの変更も Issue を起票してから始める（[開発の約束](development/contributing.md)） |

## 揃える文書（目次）

文書は標準の型に合わせて 32 本そろえる。型は Textbook Creator・Application Creator と同じで、[arc42](https://arc42.org/overview) の 12 節に、品質の要件（ISO/IEC 25010）、要件（ISO/IEC/IEEE 29148）、運用と守りの文書、観測・評価・データの設計を足したもの。要らない文書も行を消さずに理由を書く（書き忘れと「要らないと決めたもの」を区別するため）。

「場所」の列には、次のどれかを必ず書く。足りない部分がある文書は、リンクと「まだ」を両方書く。表の形を確かめるテストは、コードを作り始めたら足す。

- ある：文書へのリンク
- まだ：`まだ：#Issue の番号`。Issue を立てるまでは `まだ：<書く段>` と書き、立てたら番号に替える
- 要らない：`要らない：理由`

| 区分 | 文書 | 書くこと | 型 | 場所 |
| --- | --- | --- | --- | --- |
| 製品と要件 | 製品の目的 | 何を作り、なぜ作り、何をやらないか | arc42 1 節 | [product/proposal.md](product/proposal.md)（企画書） |
| 製品と要件 | 利用者と関係者 | 誰が、どんな場面で使い、何を期待するか | arc42 1 節・29148 | [product/stakeholders.md](product/stakeholders.md) |
| 製品と要件 | 機能の要件 | できることの全部。番号を付け、API の操作と対応させる | 29148 | [product/requirements.md](product/requirements.md)（要件定義書）。API との対応：まだ：詳細設計 |
| 製品と要件 | 品質の要件 | 品質特性ごとの目標と、確かめ方の場面 | arc42 10 節・ISO/IEC 25010 | [product/quality.md](product/quality.md)。数字の目標と品質シナリオ：まだ：基本設計 |
| 製品と要件 | 制約 | 選べないことと、技術の前提 | arc42 2 節 | [product/constraints.md](product/constraints.md) |
| 製品と要件 | ロードマップ | 時点の見通し | ― | [product/roadmap/](product/roadmap/README.md) |
| アーキテクチャ | 文脈と範囲 | 外とのつながり（Git のホスト・Anthropic・MCP のクライアント・エディタ） | arc42 3 節 | ある（[context.md](architecture/context.md)） |
| アーキテクチャ | 解決の方針 | 全体の考え方を 1 枚で（地図が正本・プログラムが先） | arc42 4 節 | ある（[solution-strategy.md](architecture/solution-strategy.md)） |
| アーキテクチャ | 構成要素 | 層・モジュールと、層をまたぐ約束（ポートとアダプター・GraphStore の口・フレームワークのアダプター） | arc42 5 節 | ある（[layers.md](architecture/layers.md)・[folders.md](architecture/folders.md)・[contracts.md](architecture/contracts.md)） |
| アーキテクチャ | 実行時の振る舞い | 主な場面での動き（取り込み → 地図 → 機能 → 流れ → 段） | arc42 6 節 | ある（[overview.md](design/overview.md)） |
| アーキテクチャ | 配置 | どこで何が動くか（今の Mac と、将来のバックエンド） | arc42 7 節 | ある（[deployment.md](architecture/deployment.md)） |
| アーキテクチャ | 横断の考え方 | 鍵・誤りの扱い・LLM の出力の確かめ方・記録 | arc42 8 節 | ある（[crosscutting.md](architecture/crosscutting.md)） |
| アーキテクチャ | 決定の記録 | なぜそう決めたかと、どう変わってきたか | arc42 9 節 | [adr/](adr/README.md)（0001〜0043）。根拠に使うスパイク報告は [spikes/](spikes/README.md) |
| アーキテクチャ | リスクと技術的負債 | 分かっている問題と借り | arc42 11 節 | ある（[risks.md](architecture/risks.md)） |
| アーキテクチャ | 用語集 | この道具の言葉（地図・入口・機能・段・結べない呼び出し・候補など） | arc42 12 節 | ある（[glossary.md](architecture/glossary.md)） |
| 詳細設計 | データの形 | コードの地図の形（点とつながりの種類）・バージョン・残す期間 | ― | ある（[data.md](design/data.md)。残す期間は置き場の詳細設計で足す） |
| 詳細設計 | API | 資源と操作、誤りの形 | OpenAPI | ある（[api.md](design/api.md)。OpenAPI はサーバーが `/openapi.json` で出す） |
| 詳細設計 | 入口ごと | Web・Desktop・CLI・MCP・VS Code の拡張 | ― | ある（[clients/cli.md](design/clients/cli.md)・[clients/web.md](design/clients/web.md)・[clients/desktop.md](design/clients/desktop.md)。MCP はまだ：詳細設計。VS Code の拡張は段 4） |
| 詳細設計 | 読み方のロードマップ | 何から・どの順で・どの粒度で読むかの選び方と出す形 | ― | ある（[roadmap.md](design/roadmap.md)） |
| 詳細設計 | ロードマップの教科書 | 「理解した」の定義、章と歩み（ウォークスルー）の決め方と出す形 | ― | ある（[course.md](design/course.md)） |
| 詳細設計 | 読む練習 | コードを読めるようになる練習の段・問い・答え合わせと、その研究の根拠 | ― | ある（[reading-practice.md](design/reading-practice.md)） |
| 詳細設計 | 画面 | 画面と操作（左の見方・流れ・段の切り替え・チャット・認証の設定） | ― | ある（[ui.md](design/ui.md)） |
| 詳細設計 | 観測の設計 | トレース・メトリクス・ログ（LLM の呼び出しとトークンを含む） | OpenTelemetry | まだ：詳細設計（`design/observability.md`） |
| 詳細設計 | 評価の設計 | 抜けのなさ（見本のリポジトリとの比べ）と、名付け・説明の採点 | ― | ある（[evaluation.md](design/evaluation.md)） |
| 詳細設計 | セキュリティ | 守るもの（社内のコード・鍵）・入口・脅威・手当て・残るリスク | 脅威モデル | ある（[security.md](design/security.md)） |
| 品質の確かめ | テストの方針 | テストの種類の使い分けと、CI で回すもの | ― | ある（[testing.md](development/testing.md)） |
| 運用 | 運用の手順 | 起動・更新・止まったときの対応 | 手順書 | ある：[operations/runbook.md](operations/runbook.md) |
| 運用 | 監視の目標 | 何を見て、どうなったら知らせるか | SLO | まだ：バックエンドで動かす前（`operations/slo.md`） |
| 運用 | 障害の振り返り | 起きたこと・原因・直したこと | ポストモーテム | まだ：起きたら（`operations/incidents/`） |
| 運用 | リリースとバージョン | バージョンの付け方と変更の記録 | ― | まだ：最初の版を出す前（`development/releases.md`） |
| 利用者向け | 使い方 | 利用者向けの手引き | ― | まだ：最初の版を出す前 |
| 利用者向け | README | 入れ方・動かし方 | ― | [README.md](../README.md)（入れ方と動かし方：まだ：最初の版） |
| 開発 | 開発の決まり | Issue・ブランチ・コミット・PR・CI | ― | [development/contributing.md](development/contributing.md)・[CLAUDE.md](../CLAUDE.md) |
| 開発 | 文書の決まり | 鮮度の分け方と、この目次 | ― | [README.md](README.md)（この文書） |
| 開発 | 依存とライセンス | 使っている部品とライセンス | ― | まだ：基本設計（`development/dependencies.md`。[要件定義書 U-08](product/requirements.md#11-未決事項)） |

## 次に作るもの

要件定義書は v1.0 で確定した（2026-12-13）。次の順で作る。

1. スパイク（`spikes/`）：Python の静的解析の道具の比べ、DuckDB の再帰 CTE と DuckPGQ での追い方、見本のリポジトリの選び方。1 本目は [tree-sitter と DuckDB でコードの地図を作る](spikes/2026-12-12-graph-index.md)（2026-12-12）
2. 基本設計：`architecture/` の文書（文脈と範囲・解決の方針・構成要素・配置・横断の考え方・リスク・用語集）と `design/overview.md`
3. 最初の ADR（[adr/README.md](adr/README.md)）：0001〜0017 を書いた（2026-12-13）
4. 評価の設計・セキュリティ・テストの方針・CI と自動マージの仕組み
5. 詳細設計：データの形（地図）・API（OpenAPI）・入口ごと・画面・観測
