# スパイク報告の一覧

先に確かめたこと（スパイク）の記録。ある日に確かめたことなので、あとから書き換えない。決めたことは [ADR](../adr/README.md) に書く（[鮮度の決まり](../README.md#鮮度の決まり)）。コードは `spikes/<名前>/` に置く。

| 日付 | 題 | 確かめたこと | コード |
|---|---|---|---|
| 2026-12-12 | [tree-sitter と DuckDB でコードの地図を作る](2026-12-12-graph-index.md) | 静的解析の地図・結べない呼び出しの残し方・FastAPI の入口・再帰 CTE での追い方・抜けの検査 | [spikes/graph_index/](../../spikes/graph_index/README.md) |
| 2026-12-13 | [結べる呼び出しを増やす](2026-12-13-resolve-more.md) | クラスの本体の型注釈・for の変数・pytest の fixture の型。測り直し | [spikes/graph_index/](../../spikes/graph_index/README.md) |
| 2026-12-13 | [フレームワークが呼ぶ関数を入口につなぐ](2026-12-13-framework-adapters.md) | alembic・pydantic・ライブラリの公開の API・特別なメソッド。届かない関数が 17 → 0（テンプレート） | [spikes/graph_index/](../../spikes/graph_index/README.md) |
| 2026-12-13 | [上書きと Protocol の実装を候補にする](2026-12-13-dispatch.md) | 上書き・Protocol の候補、値として渡すクラス、名前の根の直し | [spikes/graph_index/](../../spikes/graph_index/README.md) |
| 2026-12-13 | [CLI の道具の入口を見つける](2026-12-13-cli-entries.md) | typer・click・project.scripts。テンプレートの届かない関数が 0 | [spikes/graph_index/](../../spikes/graph_index/README.md) |
