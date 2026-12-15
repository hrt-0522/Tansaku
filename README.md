# Tansaku（探索）

リポジトリ（手元のパスか URL）を渡すと、機能の一覧を出し、選んだ機能の処理の流れ（呼ぶサービス・分岐・関数・変数）を、抜けなく、少しずつ見せる AI エージェントのシステム。

- 静的解析の「コードの地図」が正本。LLM は判断と言葉にすることだけ
- サービスと分岐 → 関数 → 変数 の順に、知りたいところだけ寄る
- 入口は Web・CLI・MCP（VS Code の拡張はあとで）

今は基本設計の段。企画書と要件定義書は v1.0 で確定した。製品のコードはまだ無く、方針を確かめたスパイクが `spikes/` にある。

文書は読み手で分ける。

| 読み手 | 場所 | 中身 |
|---|---|---|
| 人と AI | `docs/` の下の md（正本。置き方と目次は [docs/README.md](docs/README.md)） | [企画書](docs/product/proposal.md)（v1.0）、[要件定義書](docs/product/requirements.md)（v1.0）、[開発の約束](docs/development/contributing.md)、[ADR](docs/adr/README.md) |
| AI だけ | `CLAUDE.md`、`notes/`（md。これから） | 入口、実装計画と進み具合、スパイクの結果 |

人が読む HTML のサイト（`docs/site/`）は、md からコードで作る形にする予定（Application Creator の `tools/build_docs.py` と同じ。まだ無い）。

## ライセンス

[MIT](LICENSE)（Copyright (c) 2026 hrt-0522）。使う・直す・配ることは自由にしてよい。保証は無い。
