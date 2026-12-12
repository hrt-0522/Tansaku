# スパイク：tree-sitter と DuckDB でコードの地図を作る

Python のリポジトリを tree-sitter で読み、モジュール・クラス・関数と、呼び出し・import のつながりを DuckDB に入れる。FastAPI のルートなどを入口として見つけ、入口からの流れと、どの入口からも届かない関数を出す。LLM は使わない。

分かったことは [スパイク報告](../../docs/spikes/2026-12-12-graph-index.md) に書いた。製品のコードではない。

## 動かし方

```sh
cd spikes/graph_index
uv sync
uv run graph-index <リポジトリ> --trace <入口の id>   # 数字・入口・流れ・届かない関数
uv run graph-index <リポジトリ> --json                # 数字だけ
uv run graph-index tests/fixtures --trace sample_app.main.create_order
```

## 形（ポートとアダプター）

| 場所 | 役 |
|---|---|
| `src/graph_index_spike/domain.py` | 地図の形（点・つながり・入口）と、つながりの種類・状態 |
| `src/graph_index_spike/facts.py` | 読み取った事実（道具に寄らない式の形） |
| `src/graph_index_spike/ports.py` | 口：`SourceParser`・`FrameworkAdapter`・`GraphStore` |
| `src/graph_index_spike/resolver.py` | 結びつけ役。決まった手順だけで事実から点とつながりを作る |
| `src/graph_index_spike/application.py` | 読む → 結ぶ → 入口を見つける |
| `src/graph_index_spike/adapters/treesitter_parser.py` | 読む役の tree-sitter のアダプター |
| `src/graph_index_spike/adapters/frameworks.py` | FastAPI・pytest・alembic・pydantic・ライブラリの公開の API・typer・click・project.scripts・`__main__` のアダプター |
| `src/graph_index_spike/adapters/duckdb_store.py` | 置き場の DuckDB のアダプター（再帰 CTE） |
| `scripts/compare_jedi.py` | 計測用：呼び出しを Jedi の goto と比べる |
| `scripts/bench_duckpgq.py` | 計測用：DuckPGQ と比べる（DuckDB 2.0.1 では PGQ の構文が通らず、比べられなかった） |

## 確かめ方

```sh
uv run ruff check . && uv run ruff format --check . && uv run pytest -q
```
