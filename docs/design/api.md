---
title: API
kicker: TANSAKU · API
lead: サーバーの操作。Web・CLI・MCP は同じ操作を呼ぶ。どれも地図だけから答え、対象のコードは動かさない。
numbered: true
meta:
  - [型, 詳細設計（API）]
  - [関係する文書, '[画面](ui.md)・[入口ごと：CLI](clients/cli.md)・[データの形](data.md)・[ADR 0015](../adr/0015-client-server.md)']
  - [コード, '`src/tansaku/entrypoints/server/app.py`・`src/tansaku/application/usecases/operations.py`']
---

## 1. 立て方

```sh
uv run tansaku serve              # http://127.0.0.1:8765（--port で変える）
```

- 127.0.0.1 だけで待つ。ほかの機械からは読めない
- OpenAPI は `GET /openapi.json`、読める形は `GET /docs`（FastAPI が出す）
- 取り込み元は、置き場の `workspaces/` にコピーしてから読む。元のフォルダは書き換えない（[ADR 0041](../adr/0041-workspace-copy.md)）
- 同じフォルダや Git の同じ ref を再取り込みすると、地図の ID と進捗を保ち、取得・解析・記録が成功した時点で地図と本文を一緒に更新する。失敗時は再起動後も前回の組を読める。コピーの場所 `root` は成功ごとに変わる（[ADR 0069](../adr/0069-issue-293-consistent-reimport.md)）。
- 地図は CLI と同じ置き場（`--data-dir`・`TANSAKU_DATA_DIR`・リポジトリの `data/`）の DuckDB に残し、中身が同じなら使い回す（[ADR 0026](../adr/0026-map-cache-by-content.md)・[ADR 0043](../adr/0043-data-dir-in-duckdb.md)）
- 作った画面のファイルが `entrypoints/server/web/` にあれば、`/` で配る（[ADR 0033](../adr/0033-web-client-tech.md)）

### Engine として立てる（ADR 0056）

```sh
uv run tansaku engine --data-dir <置き場> --watch-stdin   # Desktop が子として起こす
```

- 127.0.0.1 の空いている番号を取り、待ち始めたら標準出力に 1 行の JSON `{"event": "ready", "port": …, "token": …, "version": …}` を出す
- 置き場に `engine.json`（pid・番号・合い言葉・版。本人だけが読める 0600）を書き、止まるときに消す。動いている Engine の札があれば `{"event": "already_running", …}` を出して `3` で終わる
- `/api` は起動ごとの合い言葉が要る：`Authorization: Bearer <token>` か、クッキー `tansaku_session`。無ければ 401（`unauthorized`）
- `GET /session?token=<token>`：合い言葉をクッキー（HttpOnly・SameSite=Strict）にして `/` へ 303 で送る。Desktop の窓が最初に開く
- `Host` が `127.0.0.1:<番号>`・`localhost:<番号>` でなければ 421（`wrong_host`）
- `--watch-stdin` なら、標準入力が閉じたら止まる（Desktop が終わった・落ちた）。止める合図（標準入力が閉じた・SIGTERM）から 5 秒で終わらない処理があっても待たず、`engine.json` を消して終わる（Issue #238）。止まったあとは、返ってこない作業（キーチェーンの許可の窓を待つ読み出しなど）が残っていても待たずにプロセスを終える（Issue #240）
- `tansaku serve` には合い言葉も Host の検査も無い（開発用）

## 2. 操作

| 操作 | すること | 中で呼ぶもの |
|---|---|---|
| `GET /api/health` | 動いているか。`busy` は AI の解説を作る仕事が走っているか（ADR 0052） | ― |
| `POST /api/maps` `{"source": "<Git の URL か手元のフォルダ>", "ref": "<ブランチ・タグ・40 文字のコミット。無くてよい>"}` | 取り込み元をワークスペースにコピーし（[ADR 0041](../adr/0041-workspace-copy.md)）、地図を作る。返すのは `id`・`root`（ワークスペースの場所）・`name`・`summary`・`origin`。`origin` は `kind`（`git` か `local`）・`source`（渡したもの）・`ref`・`commit`・`excluded`（除いた理由ごとの数：`secret`・`too_large`・`binary`・`symlink`・`submodule`・`ignored`）・`samples`（理由ごとの例。20 まで）。`id` は、手元は元のフォルダ、Git は（リポジトリ・ref）から決まる。前の形の `{"path"}` も受ける（`source` が先。画面は両方を送る） | `composition.open_source`・`composition.index_workspace` |
| `GET /api/maps` | 作った地図の一覧 | ― |
| `POST /api/fs/choose` | 本文 `{"start": "<始める場所。無くてよい>"}`。Mac では Finder の選択の窓を出し、選んだフォルダを `{"path"}` で返す。やめたら `path` は null。Mac 以外・窓を出せないときは `picker_unavailable`（[ADR 0047](../adr/0047-native-folder-dialog-on-mac.md)） | `folders.mac_choose_folder` |
| `GET /api/fs/dirs?path=` | 手元のフォルダ（無ければホーム。`~` も可）の中のフォルダだけ。`path`・`parent`・`items[{name, path, repo}]`（`repo` は `.git` か `pyproject.toml` があるか）。ファイルと隠しフォルダは返さない。トップページのフォルダブラウザ（[ADR 0046](../adr/0046-folder-picker-via-server.md)） | ― |
| `GET /api/maps/{id}` | 地図の数（`summary`） | `operations.summary` |
| `GET /api/maps/{id}/entries?framework=&offset=&limit=` | 入口の一覧（ファイルと行つき） | `operations.entries` |
| `GET /api/maps/{id}/flow?entry=&zoom=&external=&depth=` | 入口からの流れを段で絞ったもの（`rows`・`hidden`・`collapsed`）と、出てくる点の場所（`nodes`）。`zoom` は 1（層をまたぐ呼び出しだけ。飛ばした点は `via`）か 2（既定。全部）。外の呼び出しは既定で畳み、`collapsed.external` に数を出す。`external=true` で出す | `operations.flow_view`（`usecases/zoom.py`） |
| `GET /api/maps/{id}/io?entry=` | 入口の入出力と依存（ADR 0038）。`receives`（本文の形 `body`・依存の注入 `depends`。注入の先の注入は `depth` 2 以上）、`modules`（届く点の入ったモジュール・層・数）、`externals`（外のライブラリを一番上の名前でまとめ、呼ぶ数と名前）、`unresolved`（結べないつながりの数）、`outputs`（入口自身の記述を行順に並べた配列。各要素は `kind`（`returns`・`response_model`・`raises`）、`raw`（元の型表記または例外名）、`line`（1 始まり）。ルートが確定した `response_model` には `methods`（例 `["GET", "POST"]`）と `path`（prefix 込み）も付く。旧地図ではこの 2 項目を省き、記録自体が無いときは空配列） | `operations.io_view`（`usecases/inout.py`） |
| `GET /api/maps/{id}/unreachable?offset=&limit=` | どの入口からも届かない関数と手がかり | `operations.unreachable` |
| `GET /api/maps/{id}/features` | 機能の一覧（入口をモジュールでまとめたもの。[ADR 0037](../adr/0037-features-and-layers-without-llm.md)）。`aside` はテスト・見本・スパイクの機能か（名前とファイルの場所で決める） | `operations.features_view` |
| `GET /api/maps/{id}/layers` | 層ごとのモジュールと、層の向きに逆らう呼び出し | `operations.layers_view` |
| `GET /api/maps/{id}/tree` | 本体（テスト・見本・スパイクのほか）のフォルダの木。`path`・`depth`・`files`・`functions`・`classes`・`all_files`・`all_functions`（下のフォルダも含む）・`layer`（多い層）。ガイドの段 1（[ADR 0042](../adr/0042-guide-screen-and-source-view.md)） | `guide.tree` |
| `GET /api/maps/{id}/module?id=` | モジュールの札：`defs`（関数・クラスの名前と行。`methods` は種類を問わず各定義の直下にある子の数）・`uses`（呼ぶ先のモジュール）・`used_by`（呼ぶ元）・`externals`・`entries`・`layer`。ガイドの段 2 | `guide.module_card` |
| `POST /api/maps/{id}/reflexion` | 本文 `{"groups": [{"name", "places": [フォルダかファイルの場所]}], "arrows": [{"src", "dst"}]}`。推測した構造を、実際のモジュールの依存（プログラムが結んだ呼び出し・依存・参照）と比べ、`matches`（合う）・`divergences`（食い違う。例の場所 3 つまで）・`absences`（無い）・`unassigned_modules` を返す。モジュールは一番長く合う場所のまとまりに入る。知らないまとまりの矢印は `invalid_groups`（400）。ガイドの段 1（[reading-practice.md](reading-practice.md) の 6.2） | `guide.reflexion` |
| `GET /api/maps/{id}/source?file=&start=&end=` | 地図にあるファイルの行（一度に 3000 行まで）。ワークスペースの中だけを読み、LLM には送らない。地図に無いファイルは `file_not_in_map`（404） | `guide.source_lines` |
| `GET /api/maps/{id}/files` | 地図にあるファイルの一覧：`path`・`module`・`functions`・`classes`・`aside`（テスト・見本・スパイクか）。エディターの木（[ADR 0045](../adr/0045-code-editor-and-layer-graph.md)） | `code.files` |
| `GET /api/maps/{id}/outline?file=` | ファイルの中の定義（`defs`：関数・クラスの名前・行・終わりの行・親）と、そのファイルから出る呼び出し・依存（`calls`：行・元の書き方 `raw`・行き先と行き先のファイルと行・状態・理由）。エディターで名前を押して定義へ飛ぶのに使う。地図に無いファイルは `file_not_in_map`（404） | `code.outline` |
| `GET /api/maps/{id}/links?node=` | 点の場所と、呼ぶ側（`callers`）・呼ばれる側（`callees`。行の順）。無い点は `node_not_found`（404） | `code.links` |
| `GET /api/maps/{id}/impact?node=` | 関数の呼び元（`callers` に最短距離 `depth` と呼び元から選択関数の直前までの呼び出し行・状態 `paths`）、入口（`entries`）、未解決の箇所（`unresolved`）。[上限](../adr/0096-change-impact.md)で省略すると `truncated` が真。関数が無ければ `node_not_found`（404） | `impact.impact` |
| `GET /api/maps/{id}/inside?node=` | 関数・クラスの中身（ADR 0048）。関数は `{kind: "function", node, owner, params, locals, attrs: [{name, assigned, used, method}], returns}`、クラスは `{kind: "class", node, bases, methods: [{id, name, line, line_end, params}], class_vars, attrs: [{name, annotation, set_in: [{line, method}], used}]}`。変数は `{name, kind, line, annotation, default, assigned, used}`。関数・クラスでない点・無い点は `node_not_found`（404） | `code.inside`（読む役は `scope_python.py`） |
| `GET /api/maps/{id}/unresolved?offset=&limit=` | 結べない呼び出しの一覧：呼ぶ関数・元の書き方・理由の符号と説明（`explain`。プログラムの決まった文）・場所 | `code.unresolved` |
| `GET /api/maps/{id}/layer-graph` | 層どうしの依存：`layers`（高さ `rank`・モジュール数）と `edges`（`src`・`dst`・本数・向き `direction`：`down`・`skip`・`reverse`・`side`・`free`・例 5 つまで）。テスト・見本は除く | `code.layer_graph` |
| `POST /api/maps/{id}/chat` | 本文 `{"provider", "question", "context": {"view", "entry", "zoom"}, "history": [{"role", "text"}]}`。地図への問い合わせ（道具）から答える。このリポジトリの送信許可が True のときだけ、本文を読む道具 `read_source` も渡す（ADR 0035・0040・0063）。返すのは `answer`・`origin`（いつも `llm`。AI の印）・`queries`（使った問い合わせ）・`nodes`（問い合わせに出てきた点）・`cited`（答えに挙げたファイルと行と、地図にあるか）・`source_sent`（本文を読める状態で答えたか） | `chat.ask`（`usecases/chat.py`） |
| `GET /api/maps/{id}/insights` | 裏の設計読み役が作った解説と、作る仕事の状態（ADR 0044）。`{provider, consent（true・false・null）, status（idle・running・done・partial・failed。partial は全体像はあるが教科書の章の文が足りない、Issue #177）, steps: [{id, label, status（done・running・waiting・failed）, note, done, total, active_chapters?, concurrency?}]（手順。並びは consent・plan・modules・verify・overview・chapters・save、Issue #129・#145）, progress: {done, total}, chapters: {done, total}（章の文が今の中身に合っていくつあるか。許可を決める前と running の間は null）, error, failed_step?, error_code?, retryable?, overview: {purpose, how_to_read, start_at, unverified, origin}, modules: {モジュール: {role, detail, layer, key_defs, unverified, origin}}, features: {機能: {name, summary, unverified, origin}}, dropped, omitted, source_sent, prompt_version}`。中身が変わったモジュールの古い解説は出さない。完了した仕事の `generation` は再利用数 `reused` と新規生成数 `generated` を返す。実行記録がないときは null（[ADR 0088](../adr/0088-incremental-insights.md)） | `insight.view`（`usecases/insight.py`） |
| `PUT /api/maps/{id}/insights/scripts` | 本文 `{provider, excluded: 入口IDの配列}`。候補があれば GET insights に `scripts`（items の id・file・全件時の steps、excluded、pending（互換用に常に false）、empty、選択後の chapters・steps）を追加。`?preview=true` は保存も送信もせず scripts だけを返す。未設定なら全候補を除外する。保存は生成を始めず GET と同じ形を返す。対象外 ID は 409 scripts_changed、実行中の変更は 409 llm_busy。入口が残らない場合の生成 POST は 409 scripts_required | [ADR 0107](../adr/0107-script-defaults.md) |
| `PUT /api/maps/{id}/insights/consent` | 本文 `{"provider", "allow": true か false}`。このリポジトリのソースを LLM に送るかを決め、認証があれば作り始める。GET と同じ形を返す。入口が残らない場合は保留する。候補がなければ次から開くたびに裏で作る | `insight.build` |
| `POST /api/maps/{id}/insights?provider=…` | 通常は有効な解説を再利用する。`&force=true` を付けたときだけ選択範囲をすべて再生成する。実行中の全再生成は 409 `llm_busy`。許可を決めていなければ `consent_required`、認証が無ければ `no_credential` | `insight.build` |
| `PUT /api/settings/provider` | `{"provider":"claude"}` または `{"provider":"codex"}` を保存。選択と認証状態を返す。チャット・許可・解説再開で送信先を省略すると従来どおり claude 扱い | [ADR 0071](../adr/0071-codex-provider.md) |
| `POST /api/settings/codex/login` | Codex 選択中にブラウザで ChatGPT 認証。終了時に状態を返す | `codex.status` |
| `GET /api/settings/llm` | Codex は provider=codex、model=gpt-6.2-sol、kind・last4 は null、未接続時は setup とログイン可能なら can_login=true。Claude は従来の形。`{configured, kind, last4}`。値そのものは返さない（ADR 0034） | `credentials.status` |
| `PUT /api/settings/llm` | Claude 選択中のみ。本文 `{"kind": "setup_token" または "api_key", "value": "…"}`。OS のキーチェーンに残し、`GET` と同じ形を返す。取り違え（API キーをトークンとして入れたなど）・短すぎ・空白入りは断る | `credentials.save` |
| `DELETE /api/settings/llm` | Claude 選択中のみ。Claude の認証を消す | `credentials.clear` |
| `GET /api/maps/{id}/progress` | 地図ごとの学んだ記録（ガイドの進み具合・答え・たどった道、ロードマップの読んだ印。Issue #112）。`{"items": {"<鍵>": <値>}, "updated_at": {"<鍵>": "<ISO>"}}`。サーバーの裏の DuckDB に残し、サーバーを立て直しても残る | `progress.read`（`usecases/progress.py`） |
| `PUT /api/maps/{id}/progress/{key}` | 本文 `{"value": <JSON>}`。鍵は英小文字・数字・`._-` の 1〜100 文字（画面は `guide`・`roadmap.read`・`course.read`・`reading.places`）。値の形は画面が決め、256 KiB まで。同じ鍵は置き換える。`GET` と同じ形を返す | `progress.save` |
| `DELETE /api/maps/{id}/progress/{key}` | その鍵の記録を消す | `progress.delete` |
| `DELETE /api/maps/{id}` | 読み込んだリポジトリについて Tansaku が持つものをまとめて消す（Issue #190・[ADR 0053](../adr/0053-delete-repository.md)）。一覧の記録・学んだ記録・地図・解説と許可・Tansaku のコピー（置き場の `workspaces/` の下だけ）。元のフォルダやリポジトリには触らない。`{"deleted": id}` を返す。無い id は 404 `map_not_found`、解説を作っている途中は 409 `insights_running` | `SourceRegistry.forget`・`InsightStore.forget_repo`・`composition.remove_workspace` |
| `GET /api/settings/git` | 非公開のリポジトリの鍵が入っているホスト。`{"items": [{"host", "last4"}]}` | `credentials.git_status` |
| `PUT /api/settings/git` | 本文 `{"host": "github.com", "value": "<トークン>"}`。ホストごとにキーチェーンに残す。取り込みのときだけ git の子のプロセスの環境に入れる | `credentials.git_save` |
| `DELETE /api/settings/git/{host}` | そのホストの鍵を消す | `credentials.git_clear` |
| `GET /api/maps/{id}/course` | ロードマップの教科書の章の一覧（[course.md](course.md) の 6 節の形）。歩みは章ごとに引く。章は `entry` と、この章で読む入口の一覧 `entries`（DB の移行は版ごとに upgrade と downgrade の 2 つ）を持つ。機能の名前は、設計読み役が書いていればそれ（`named_by: "llm"`） | `operations.course_view` |
| `GET /api/maps/{id}/course/{chapter}` | 教科書の 1 章（歩みと項目。歩みは呼ばれ方 `edge`（calls・depends・references。入口は null）を持つ。歩みに分かれ道・出口の行と、呼ばれる分かれ道を添える。AI の文があれば章の `ai` と各歩の `ai`。形は [course.md](course.md) の 8.4 節）。無い章は 404 `chapter_not_found` | `operations.course_chapter_view` |
| `GET /api/maps/{id}/roadmap?all=` | 読み方のロードマップ（[roadmap.md](roadmap.md) の 3 節の形）。`all=true` で上限を外し、全部を返す（画面の「ほか N 件を見る」） | `operations.roadmap_view` |

- 一覧はどれも `{"total", "offset", "limit", "items"}` で返す。`limit` の既定は 50。総数を必ず返し、黙って落とさない
- `summary` は `files`（モジュールの数）・`nodes`（種類ごと）・`calls`（状態ごと）・`entry_points`・`frameworks`（フレームワークごとの入口の数）・`unreached_functions`
- 開いた地図の一覧も同じ DuckDB に残す。サーバーを立て直しても、`GET /api/maps` は残した記録を新しい順に返し（`updated_at` 付き）、`GET /api/maps/{id}` などはメモリに無ければ置き場から読み戻す（[ADR 0043](../adr/0043-data-dir-in-duckdb.md)）。`--no-cache` のときは残さない

### 以前の解説を読む

[ADR 0106](../adr/0106-previous-insights.md) により、保存済み解析の GET では現行の指紋と一致しない解説も、対象と条件を確認できた場合に返す。`insights.previous` は概要またはモジュールに以前の文を含むかを示す。個別には `overview.previous`、`modules[id].previous`、`course.parts[].previous`、章の `ai.previous` が true になる。章の印は各ステップと共通処理の要点にも適用する。未指定は現行扱い。以前の文だけがある場合、`status` は idle、現行の完了件数は 0 のまま。GET は生成を開始しない。

版 2 の保存済み解析にファイル指紋がなくても、送信先ごとに本文同意を確認できれば、保存済みソースから当時の入力を照合する。次回の生成から外れた補助入口も、全件の地図で照合できた章は引き続き読める。[ADR 0108](../adr/0108-legacy-map-insights.md)

### ステップ 6 の章とパートの進捗

`GET /api/maps/{id}/insights` の `steps` から `id` が `chapters` の要素を読む。[ADR 0077](../adr/0077-chapter-part-progress.md) に従い、従来の項目に `active_chapters` を加える。次は合成データで 2 章を同時に処理したときの応答から、この要素を抜き出した例。

```json
{
  "id": "chapters",
  "label": "AI が教科書の章ごとに、各ステップを説明する",
  "status": "running",
  "note": "初めて書く章 3",
  "done": 1,
  "total": 3,
  "active_chapters": [
    {"id": "f1", "title": "GET /short", "done": 0, "total": 1},
    {"id": "f2", "title": "GET /long", "done": 17, "total": 18}
  ]
}
```

- 手順の `done` と `total` は完了した章数と全章数。例では本の前半だけが完了し、残る 2 章は作成中。実行中も応答直下の `chapters` は従来どおり `null` で、直下の `progress` はモジュールと全体像の進捗を表す。
- 一覧の `id` と `title` は現在の目次の章 ID と章名。配列の位置や章名で識別しない。最初のパートの処理を始めてから章の処理が終わるまで、再試行中も 1 章につき 1 件を返す。本の前半や全件再利用した章は一覧に載らない。
- 一覧の `total` は先頭を含む実際の分割数（分割なしは 1）。`done` は今の指紋で再利用できた数と今回保存できた数の合計。順不同で終わるため、17 件完了でも次に必要なのが 18 番とは限らない。最後の保存で一覧から消え、手順の完了数が 1 増える。
- 完了・失敗・キャンセル後は一覧が空になる。手順の開始前、サーバー再起動後、旧版では項目が無い場合もあり、空配列と同じ扱いにできる。

### ステップ 6 の並列状況

[ADR 0083](../adr/0083-concurrency-status.md) に従い、`GET /api/maps/{id}/insights` の `steps` で `id` が `chapters`、`status` が `running` の間だけ、任意項目 `concurrency` を返す。本の前半と、章の先頭・続きへの送信を含む。次は合成リポジトリと偽モデルを使った API テストの応答から、この手順の 3 項目を抜き出した例。2 件の送信中に Mac のメモリが危険になった。

```json
{"id":"chapters","status":"running","concurrency":{"running":2,"waiting":0,"limit":0,"ai_limit":32,"memory_limit":0,"memory_pressure":"critical","reason":"memory"}}
```

別の例では、端末の上限に空きがあっても AI の混雑で 1 件が再試行を待っている。

```json
{"id":"chapters","status":"running","concurrency":{"running":0,"waiting":1,"limit":4,"ai_limit":16,"memory_limit":4,"memory_pressure":"normal","reason":"ai"}}
```

- `running` は AI の応答を待っている送信数。検証や保存は含まない。`waiting` は開始枠・送信枠・再試行を待つ件数。0 は待ち仕事なしを表し、まだ作られていない仕事や保存済みの仕事は数えない。
- `ai_limit` は混雑に応じて調整する上限、`memory_limit` は端末の上限。`limit` は両者の小さい方で、端末の監視に非対応なら AI 側の値を使う。利用枠切れなどでジョブ全体の新規送信を止めている間は 0。上限が下がっても既に送信した分は続く。
- `memory_pressure` は `normal`（正常）、`warning`（警告）、`critical`（危険）、`unknown`（取得失敗・未知の値、端末上限 1）、`unsupported`（非対応、端末上限は `null`）。正常に戻っても安定を確かめる間は上限が 0 のことがある。

`reason` は次の順で決める主な理由。複数の要因があるときは、両方の上限と待機数も参照する。

1. AI による全体停止・回復時刻待ちは `ai`。個別の再試行待ちも端末上限が 0 でなければ `ai`。
2. 端末上限が初期の最大並列数を下回り、AI 側以下なら、警告・危険・取得失敗は `memory`、正常時の初期の増加は `ramping_up`、抑制後の正常時は `recovering`。
3. AI 側の上限が下がっている場合、増加に転じるまで `ai`、増加に転じた後は `recovering`。
4. 通常の上限で空きを待つときは `capacity`、待ち仕事がなければ `no_waiting`。

既存の `progress`、章数、`active_chapters`、失敗時の項目は変わらない。開始前・完了・失敗・キャンセル後や旧版では `concurrency` がない。欠落時は並列状況が不明として扱う。再開時には新しいジョブの値を返す。

### 解説生成の失敗

`GET /api/maps/{id}/insights` と同じ形式の応答では、ジョブが `failed` の間だけ直下に 3 項目を加える（[ADR 0081](../adr/0081-generation-error-codes.md)）。既存の `error` は文字列のまま。生成開始前の HTTP 409 などは従来どおり。以下は合成した応答の抜粋。

```json
{"provider":"claude","status":"failed","error":"AI の認証を確認してください","failed_step":"modules","error_code":"authentication","retryable":false}
```

```json
{"provider":"codex","status":"failed","error":"Codex から 110 秒間応答がありませんでした。もう一度お試しください","failed_step":"chapters","error_code":"idle_timeout","retryable":true}
```

`failed_step` は `steps` の手順 ID。特定できなければ `null`。`retryable` は設定や入力を変えずに再試行を勧められるかを表す。自動再開の有無は従来どおり `error` の案内で確認する。再開後や旧版では新項目がなくてもよい。

章の保存数が合計に達した後も、本文の送信が許可されていれば手順 6 で保存済みの内容を照合する。`chapters` の `note` は「章の最終照合」（分割した続きも含む）または「概要の最終照合」（機能要約も含む）となる。失敗時はこの固定文を残す。未分類の例外は `unknown` のまま、手順 7 は待ちとなる。

| error_code | 判定の根拠の例 | retryable |
|---|---|---|
| `authentication` | 認証なし、Claude の `authentication_failed`、Codex の `unauthorized`、HTTP 401 | false |
| `model_unavailable` | Codex の `modelNotFound` | false |
| `network` | 接続例外、HTTP 応答のない接続失敗・ストリーム切断 | true |
| `idle_timeout` | Codex の監視で 110 秒間モデルの応答がない | true |
| `rate_limit` | HTTP 429、明示された利用枠の拒否・使い切り、予算超過 | 自動再開の対象なら true、予算超過は false |
| `input_too_large` | 送信前のサイズ超過、HTTP 413、Codex の `contextWindowExceeded` | false |
| `unknown` | 400・403・404 だけの応答、未分類の例外、中止、原因を特定できない混雑 | 自動再開の対象（503 など）のみ true |

## 3. 誤りの形

```json
{"error": {"code": "map_not_found", "message": "地図が無い：..."}}
```

| code | HTTP | いつ |
|---|---|---|
| `path_not_found` | 400 | `POST /api/maps` のフォルダが無い |
| `invalid_source` | 400 | 受けない取り込み元（`http://`・`file://`・鍵入りの URL・おかしな ref・手元のフォルダに ref など）か、`source` も `path` も無い |
| `git_auth_failed` | 401 | リポジトリが無いか、非公開で鍵が無い・違う |
| `repo_too_large` | 413 | 取り込むものが上限（1 GiB・20 万ファイル、置き場全体で 10 GiB）を超えた |
| `fetch_failed` | 502 | 取り込めなかった（つながらない・ref が無い・時間切れ）。文の URL の利用者の部分は伏せる |
| `git_unavailable` | 503 | git のコマンドが無い |
| `progress_too_large` | 413 | 学んだ記録の値が 256 KiB を超えた |
| `map_not_found` | 404 | `id` の地図が無い（作っていない・サーバーを立て直した） |
| `entry_not_found` | 404 | `entry` の点が地図に無い |
| `zoom_not_ready` | 400 | 段 3（変数）を頼んだ。地図に値の流れを足すまで出せない |
| `cache_busy` | 503 | 地図のファイル（`maps.duckdb`）を、ほかの Tansaku のプロセスが使っている。10 秒まで待ってやり直してから返す（Issue #90） |
| `no_credential` | 409 | LLM の認証が入っていない。チャットと解説は LLM を呼ばない（手元のログインに落ちない） |
| `provider_changed` / `llm_busy` | 409 | 古い送信先での要求、または処理中の切替。送信を止める |
| `consent_required` | 409 | このリポジトリのソースを LLM に送るかを、まだ決めていない（ADR 0044） |
| `llm_failed` | 502 | LLM が答えを返せなかった（回数の上限・つながらないなど）。文に認証の値は入れない |
| `invalid_credential` | 400 | 入れた LLM の認証がおかしい。文に値は入れない |
| `invalid_request` | 400 | 頼みの形が違う。FastAPI の既定と違い、入れた値（input）は返さない（認証の値を返さないため） |
| `keyring_unavailable` | 503 | OS のキーチェーンが使えない（キーチェーンの無い Linux など）。平文のファイルには落とさない |
| `dir_not_found` | 404 | フォルダが無い（`/api/fs/dirs`） |
| `not_a_directory` | 400 | フォルダではない（`/api/fs/dirs`） |
| `dir_unreadable` | 403 | フォルダを読めない（`/api/fs/dirs`） |
| `unauthorized` | 401 | Engine（`tansaku engine`）で、合い言葉が無いか違う |
| `wrong_host` | 421 | Engine で、`Host` が 127.0.0.1・localhost の待っている番号でない |
| `picker_unavailable` | 501 | この機械ではフォルダの選択の窓を出せない（Mac 以外など）。画面は自分の中のフォルダブラウザを使う |

## 4. まだ無いもの

- 段 1 の分岐と段 3（地図に分岐と値の流れを足してから）、答えの点を真ん中の画面で光らせる、MCP からの質問
- CLI と MCP がこの HTTP の API を呼ぶ形（今の CLI は同じ `operations` を中で直に呼ぶ）

## 前回からの変更（[ADR 0093](../adr/0093-reading-changes.md)）

- `GET /api/maps/{map_id}/reading-changes` は `previous` と `current`（各 `{commit, fingerprint}`、未記録なら null）、選択中の `provider`、本文送信の `consent`、相対パス順の `items` を返す。各項目は `file`、`kind`（added / modified / deleted）、今回のコードを開けるかを示す `readable`。Git 情報がなければ commit は null。二版があり items が空なら差分なし。
- 同じ URL に `POST` するときは表示中の `previous`、`current`、`provider`、対象の `file` を指定する。本文はクライアントから受け取らない。応答の `behavior` は今回の挙動、`impact` は影響の推測（不明なら空文字）、`line` は 1 始まり、`quote` はその行、`function` は該当する関数名または null。`origin` は llm、`source_sent` は true。
- 版や送信先の不一致、同意・認証の不足は 409、対象外・根拠不足は 422、モデルの失敗は 502。許可の変更は既存の `PUT /api/maps/{map_id}/insights/consent` を使う。

### Git の変更行と解説（[ADR 0097](../adr/0097-verified-git-diff.md)）

対象は地図の指紋に含まれる .py、.ts、.tsx、.go、.rs の追加・変更・削除。削除したファイルは前回の本文だけを照合する。

- `POST /api/maps/{map_id}/reading-changes/preview` に上記の二版と送信先、ファイルを渡す。外部には送信しない。照合成功時は `verified: true`、前後の抜粋 `before` と `after`（各行は `line`、`quote`、変更行かどうかの `changed`）、省略の有無 `truncated`、確認値 `token` を返す。不一致は `verified: false` と `reason: mismatch`、取得・比較不能は `reason: unavailable` を返す。
- `POST /api/maps/{map_id}/reading-changes` に同じ入力と `preview`（確認値）を渡す場合だけ前後比較を行う。前回の行があれば `allow_previous: true` が必須。確認値の不一致や同意不足は 409。応答は `change`、`impact`、前後それぞれの根拠 `before` と `after`（行番号と引用、ファイルが存在しない側は null）、`origin` と `source_sent`。確認値を省略したときは従来どおり今回だけを解説する。
