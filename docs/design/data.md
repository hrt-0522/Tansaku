---
title: データの形
kicker: TANSAKU · データの形
lead: コードの地図の形（点・つながり・入口）と、その決まり。地図の鍵と版。
numbered: true
meta:
  - [型, 詳細設計（データの形）]
  - [関係する文書, '[用語集](../architecture/glossary.md)・[横断の考え方](../architecture/crosscutting.md)・[ADR 0007](../adr/0007-edge-status.md)・[ADR 0023](../adr/0023-llm-edges-are-candidates.md)']
  - [コード, '`src/tansaku/domain/map.py`・`domain/reach.py`・`adapters/store/`']
---

## 1. 点（Node）

| 項目 | 意味 |
|---|---|
| id | 地図の中で 1 つだけ。Python では完全修飾名（例：`app.api.create_user`、メソッドは `app.services.OrderService.place`）。モジュールの名前は名前の根（[ADR 0012](../adr/0012-source-roots.md)）から付ける。同じモジュールの名前が別のプロジェクトにもあるときは、そのプロジェクトの全部のモジュールの前に、プロジェクトの場所を付ける（例：`spikes/graph_index/tests.test_cli.test_x`。[ADR 0025](../adr/0025-project-prefix-on-collision.md)）。同じ段で同じ名前を定義し直したときは、2 つ目からの id の後ろに `@L<行>` を付ける（例：`app.make.inner@L21`。[ADR 0036](../adr/0036-redefinition-node-ids.md)） |
| kind | `module`・`class`・`function`（段 3 の変数は、あとで足す） |
| name・path・line_start・line_end | 名前と、ファイルと行（どの点にもファイルと行を付ける） |
| class_shape | Python のクラスで、解決できた親からの継承も含めて、例外（`exception`）、型付き項目の宣言（`declared_fields`）、型付きまたは 2 項目以上の `self` 属性への代入（`instance_fields`）の順に最初に当てはまるもの。その他と旧版は `unknown` |
| parent | 入れ物の点（モジュール → クラス → メソッド）。無ければ空 |

同じプロジェクトの中でモジュール名が重なるときは、その名前の全ファイルをプロジェクト相対パスで区別する（[ADR 0070](../adr/0070-issue-292-module-collisions.md)）。たとえば `app.py` と `src/app.py` の `run` は `app//app.run` と `src/app//app.run` になる。`from app import run` のようにどちらか決められない import は `unresolved`（理由 `ambiguous_module`）とし、結び先を空にする。

## 2. つながり（Edge）

| 項目 | 意味 |
|---|---|
| src・dst | 出る点と指す点。結べない・外のときは dst が空 |
| kind | `contains`・`imports`・`calls`・`references`・`decorated_by`・`depends`・`returns`・`response_model`・`raises` |
| status | `resolved`・`candidate`・`unresolved`・`external`（[ADR 0007](../adr/0007-edge-status.md)） |
| reason | なぜその状態か（`getattr`・`dict_dispatch`・`inherited`・`super`・`llm` など）。定義し直しは、最初の定義から 2 つ目からの定義への `depends`・`resolved`・`redefinition` |
| raw・line | 元の書き方と行（結べないつながりを見せるため） |
| target | 外のつながりが指す名前（例 `sqlmodel.Session.add`・`builtins.len`）。入出力の「外のライブラリ」に使う（[ADR 0038](../adr/0038-entry-io-from-map.md)） |
| route_methods・route_path | 同じデコレータから確定した HTTP メソッドの組と prefix 込みのパス。FastAPI の登録経路に付く depends にも記録する。パス不明は depends では `?`、response_model では両方とも NULL（[ADR 0072](../adr/0072-response-model-routes.md)） |
| origin | 誰が足したか：`program` か `llm` |
| confidence | 確からしさ：`high`・`medium`・`low`（LLM が足したときに要る） |

候補は、1 つの候補を 1 本のつながりにする。同じ呼び出しに候補が 3 つあれば、3 本になる。

### 入口の宣言と例外（#81）

- `returns` は関数の戻り値の型注釈、`response_model` は FastAPI のルートごとの明示的な指定。名前・修飾名・添字・和型・文字列・`None` などの表記と行を残す。単独のクラス名なら結び、複合型などは全体の表記を `raw` に残す（`unresolved`、理由 `annotation`）。動的な呼び出しを含む型式は扱わない
- `raises` は `raise Error` や `raise pkg.Error(...)` と書いた場所からクラスへ結ぶ。引数や `from` の原因は含めない。外部は組み込み例外と FastAPI・Starlette の `HTTPException`・`WebSocketException` に限る。クラスと分からない式や裸の `raise` は対象外
- これらは呼び出しの流れや依存の集計に含めない。捕捉される例外も記述として残す。実際の戻り値の型や例外の伝播は推測しない

## 3. 入口（EntryPoint）

| 項目 | 意味 |
|---|---|
| node_id | 入口の点 |
| framework・kind | 見つけたアダプターと種類（例：`fastapi`・`route`、`pytest`・`test`） |
| method・path | API のルートなら、HTTP のメソッドとパス。複数の登録先は経路ごとに記録する |
| route_name | FastAPI の明示した名前。省略時は関数名。動的な指定、旧版、ほかの入口では NULL |

## 4. 地図の決まり

地図を残す前に、プログラムが確かめる（`check_map`）。索引のユースケース（`application/usecases/indexing.py`）は、外れたら `InvalidMapError` を出し、地図を返さない。

- 点の id は重ならない。親は地図にある
- つながりの出る点と指す点は地図にある
- `resolved` と `candidate` は結び先を持つ。`unresolved` と `external` は持たない
- `unresolved` と `candidate` は理由を持つ
- LLM が足したつながりは `candidate` にし、確からしさを付ける（[ADR 0023](../adr/0023-llm-edges-are-candidates.md)）
- 入口の点は地図にある

## 5. たどる

入口から、選んだ種類のつながりで幅優先にたどり、届いた点と最短の深さを返す（`reach`）。輪があっても 1 回ずつ。結び先の無いつながりは飛ばし、候補はたどる。置き場（DuckDB の再帰 CTE）の答えは、この手順の答えと同じでなければならない（口の約束のテスト `tests/contract/test_graph_store.py` で比べる）。DuckDB では `USING KEY` で点ごとに 1 行だけ持ち、初めて届いた深さを最短にする（[ADR 0024](../adr/0024-reach-using-key.md)）。

## 6. 置き場の表（DuckDB）

| 表 | 中身 |
|---|---|
| maps | 地図の鍵（`map_id` は鍵のハッシュ）。リポジトリ・コミット・形の版・アダプターの組 |
| nodes・edges・entry_points | 上の形と同じ列に `map_id` を足したもの |
| progress | 地図ごとの学んだ記録（Issue #112）。地図の id・鍵・値（JSON。形は画面が決める）・最後に残した時。（地図の id・鍵）で 1 つ |
| sources | 開いた地図の記録（[ADR 0043](../adr/0043-data-dir-in-duckdb.md)）。API の `id`・ワークスペースの場所・出どころ（種類・取り込み元・ref・コミット・除いた数と例）・地図の鍵・数（`summary`）・最後に作った時。同じ `id` は置き換える |
| readings | 開いた地図の id・リポジトリ・現在と直前の版（[ADR 0087](../adr/0087-reading-snapshots.md)）。各版は Git コミット ID（任意）・入力全体の指紋・相対パス別の SHA-256 を持つ。初回は直前の版がなく、比較結果は未定。 |
| insights | LLM の解説（ADR 0044）。（種類・鍵・指紋）と中身の JSON。鍵は「リポジトリ + モジュール」、指紋はモデル・送信許可・指示文・材料と参照先から決まる。種類 `generation` は全再生成の世代 ID をリポジトリ・送信先ごとに 1 件持つ（[ADR 0088](../adr/0088-incremental-insights.md)）。サーバーはファイルが変わるまで中身を覚えて読む（ADR 0055） |
| source_consent | リポジトリごとの、ソースを LLM に送る許可 |

### AI の解説を表として読む（ADR 0054）

`insights` の JSON から取り出すビューがある。DuckDB の画面（`duckdb -ui`）で表として並ぶ。鍵の頭（`\0` の前）が `repo`、章は入口の関数（`entry`）で分ける。配列の項目は 1 つ 1 行で、並びの番号 `n` が付く。

| ビュー | 1 行が表すもの | 主な列 |
|---|---|---|
| insight_chapters | 機能の章 | repo・entry・title・intro・access・flow・unverified |
| insight_chapter_steps | 章のステップ（長い章の続き `chapter_more` も同じ章の行として出す） | entry・n・step・node_id・summary・what・why・tip |
| insight_chapter_terms・_pitfalls・_questions | 章の言葉・つまずく所・確かめの問い | entry・n・（term・explain／text／q・a） |
| insight_book | 第 0〜2 章 | purpose・problem・users・idea・journey・where_to_add |
| insight_use_cases・_glossary・_stack・_data | 使い方・用語・技術・大事なデータ | n と各項目 |
| insight_modules・insight_overview | モジュールの役目・全体像 | module・role・detail・layer／purpose・how_to_read |

ファイルは同時に 1 つのプログラムしか開けない。動いているサーバーの置き場は、コピーしてから開く。

```sql
-- 章ごとのステップ数と、確かめられない名前の数
SELECT c.title, count(s.n) AS steps, any_value(c.unverified) AS unverified
FROM insight_chapters c LEFT JOIN insight_chapter_steps s USING (repo, entry)
GROUP BY c.repo, c.entry, c.title ORDER BY c.title;

-- ある関数を説明しているステップ
SELECT entry, step, summary, what FROM insight_chapter_steps WHERE node_id LIKE '%reset_password%';

-- つまずく所を全部
SELECT c.title, p.n, p.text FROM insight_chapter_pitfalls p JOIN insight_chapters c USING (repo, entry);
```

同じ鍵で残すと、前の地図を消して入れ直す（1 つのトランザクション）。

置き場のファイルは、データの置き場（既定はリポジトリの `data/`）の `maps.duckdb` 1 つ。ファイルはひとつのプロセスしか開けない。ほかのプロセス（起動し直す前のサーバーなど）が鍵を持つ間は、間を空けながら 10 秒まで開き直し、だめなら `StoreBusy` を出す（サーバーは 503 `cache_busy`）。

## 7. 地図の鍵と版

- 地図は（リポジトリ・コミット・地図の形の版・アダプターの組）で 1 つ（`MapKey`）。アダプターの組は並びに寄らない
- 地図の形の版（`SCHEMA_VERSION`）は、この文書の形か作り方を変えたら上げる。今は 10（[FastAPI の登録経路と共通依存](../adr/0104-fastapi-shared-auth.md)）。版 9 でクラスの構造を追加した（[クラスの分類](../adr/0103-domain-data.md)）。版 5 で response_model にルートを追加した。版 4 で同じプロジェクトの同名モジュールを区別した。版 3 で入口の宣言と例外を、版 2 で外のつながりに `target` を足した（[ADR 0038](../adr/0038-entry-io-from-map.md)）。旧版の保存内容はそのまま読める。新たに索引を作るときは版を区別する
- コミットの欄には、ワークスペースの中身の指紋（読む役が開くファイルの相対パスと中身の sha256）を入れる。リポジトリの欄は出どころにする（手元は元のフォルダの絶対パス、Git は `git:<ホスト>/<パス>`。[ADR 0041](../adr/0041-workspace-copy.md)）。同じ鍵の地図があれば作り直さず使い回す（[ADR 0026](../adr/0026-map-cache-by-content.md)）
- 残す期間は、置き場の詳細設計で決める
