# Tansaku（探索）

Tansaku は、Python、TypeScript（TSX を含む）、Go、Rust のリポジトリを読み、Web API や公開関数などの入口から関数の呼び出しをたどれるツールです。対象のコードを実行せずに、処理の流れとソースコードを行き来できます。

## 注文の種類で、どの処理が変わる？

[サンプル](tests/fixtures/sample_repo) の注文登録 API `POST /orders` を開くと、入口の `create_order` から `OrderService.place` に進みます。その先には `handle_express` と `handle_normal` の両方が「候補」として並びます。

![注文登録の処理フロー。create_order から OrderService.place を展開し、入力の検証と配送処理の候補を表示](docs/images/readme/order-flow.png)

**関数名を押すと、定義に移れます。** `place` の 10〜12 行目を見ると、注文の `kind` を `handle_` につなげて呼び先を決めています。たとえば `express` なら `handle_express` です。

![orders.py の place 関数。中央に getattr で呼び先を選ぶコード、右に呼び元と呼び先の一覧](docs/images/readme/order-code.png)

静的解析だけでは、実行時の値や型によって変わる呼び先を特定できないことがあります。複数の可能性がある箇所は「候補」、呼び先を特定できなかった箇所は「結べない」と表示します。

## TypeScript を読む

`.ts` と `.tsx` が混在していても、公開関数、クラスの公開メソッド、`main` などから読み始められます。たとえば `import { run as go } from "./lib"` の `go()` を押すと、呼び先が一意なら `lib.ts` の `run` に移ります。

対象側の依存のインストールや設定の実行は不要です。`.d.ts` と `node_modules` は除きます。パス別名や動的な呼び出しなど、追えない場合があります。構文エラーのファイルは「結べない」の一覧で確認できます。[解析の範囲](docs/adr/0091-typescript-analysis.md)

## Go を読む

`package main` の `main`、`init`、公開関数や公開メソッドから読み始められます。たとえば `s := &Server{}` のあとにある `s.Run()` を押すと、同じパッケージの別ファイルにある `func (s *Server) Run()` に移れます。

Go のインストールやビルドは不要です。`go.mod` の module 行と import を照合し、パッケージをまたぐ呼び出しもたどります。インターフェース越しの呼び出しなど、行き先を絞れないものは「結べない」に残ります。[解析の範囲](docs/adr/0094-go-analysis.md)

## Rust を読む

`main`、公開関数、`impl` の公開メソッド、`#[test]` から、別ファイルの `mod` や関連関数をたどれます。地図で呼び先を選ぶと、定義のあるファイルと行を開けます。

Rust のインストールは不要です。Cargo やビルドスクリプトを実行せず、マクロの展開やトレイトの実装選択が必要な呼び出しは「結べない」に残します。[解析の範囲](docs/adr/0095-rust-analysis.md)

## 手元で試す

Python 3.13 以上、[uv](https://docs.astral.sh/uv/)、Node.js 22.12 以上と npm を用意し、Tansaku のリポジトリのルートで実行します。サンプルを読むのに AI の設定は不要です。

```sh
uv sync --locked
npm --prefix clients/web ci --no-audit --no-fund
npm --prefix clients/web run build
uv run tansaku serve
```

1. [ブラウザで Tansaku を開き](http://127.0.0.1:8765/)、`tests/fixtures/sample_repo` を入力して「読み込む」を押します。
2. AI の解説は「今は決めない」を選び、左の「エントリーポイント」で `POST /orders` の `create_order` を押します。
3. 「処理フローの追跡」で「すべて開く」を押し、木の中の `OrderService.place` を選ぶと、上のコードを確認できます。

## AI に質問する・解説を読む（任意）

「設定」で送信先を選びます。Claude（Anthropic）にはセットアップトークンか API キーを登録します。Codex（OpenAI）は「ChatGPT でログイン」を使います。

コードの送信には送信先ごとの同意が必要です。送る内容を確認し、外部に共有できる範囲で使ってください。

補助スクリプトの入口は、初期設定では解説の生成から外れます。「詳細設定」で必要な入口を選んで保存できます。保存だけでは生成は始まりません。対象から外した章も、保存済みの解説は引き続き読めます。

[文書の目次](docs/README.md) · [Web の開発手順](docs/design/clients/web.md) · [開発の約束](docs/development/contributing.md) · [MIT ライセンス](LICENSE)
