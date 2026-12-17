# Tansaku（探索）

Tansaku は、Python のリポジトリを読み、Web API などの入口から関数の呼び出しをたどれるツールです。対象のコードを実行せずに、処理の流れとソースコードを行き来できます。

## 注文の種類で、どの処理が変わる？

[サンプル](tests/fixtures/sample_repo) の注文登録 API `POST /orders` を開くと、入口の `create_order` から `OrderService.place` に進みます。その先には `handle_express` と `handle_normal` の両方が「候補」として並びます。

![注文登録の処理フロー。create_order から OrderService.place を展開し、入力の検証と配送処理の候補を表示](docs/images/readme/order-flow.png)

**関数名を押すと、定義に移れます。** `place` の 10〜12 行目を見ると、注文の `kind` を `handle_` につなげて呼び先を決めています。たとえば `express` なら `handle_express` です。

![orders.py の place 関数。中央に getattr で呼び先を選ぶコード、右に呼び元と呼び先の一覧](docs/images/readme/order-code.png)

Python の静的解析だけでは、実行時の値や型によって変わる呼び先を特定できないことがあります。複数の可能性がある箇所は「候補」、呼び先を特定できなかった箇所は「結べない」と表示します。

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

[文書の目次](docs/README.md) · [Web の開発手順](docs/design/clients/web.md) · [開発の約束](docs/development/contributing.md) · [MIT ライセンス](LICENSE)
