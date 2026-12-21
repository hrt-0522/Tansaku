---
title: 開発の約束
kicker: TANSAKU · 開発の約束
lead: 直すときの手順と、ブランチ・コミット・PR の書き方、出す前に確かめること。どの変更もこの手順で進め、飛ばさない。
numbered: true
meta:
  - [型, 'Textbook Creator の docs/development/contributing.md・Application Creator の CLAUDE.md と同じ']
  - [関係する文書, '[文書の目次](../README.md)・[制約](../product/constraints.md)・[CLAUDE.md](../../CLAUDE.md)']
---

## 直すときの手順

機能を足すのも、不具合を直すのも、文書を直すのも、同じ手順で進める。**手順は飛ばさない。とくに Issue の起票は、どんなに小さな変更でも必ずする。**

1. **Issue を起票する**：何を直すか（不具合なら、起きること・再現の仕方・影響）と、完了の条件を GitHub の Issue に書く。細かい手順と経過も Issue に残す。Issue の無い変更は始めない
2. **ブランチを切る**：main から、Issue ごとに 1 つ切る（名前は [ブランチ名](#ブランチ名)）
3. **[設計を見直し](#コードを変えるたびに設計を見直す)、単体テストを先に用意する**（コードを変えるとき）
   - 機能の追加や不具合の修正では、期待する振る舞いをテストに書き、実装前に**意図した理由で落ちることを確かめる**
   - 振る舞いを変えないリファクタリングでは、今の振る舞いを押さえるテストが足りなければ先に補い、変更の前後で同じテストが通ることを確かめる
   - 文書だけの変更には、テストは要らない
4. **実装する**：テストが通るまで直す
5. **出す前に手元で確かめる**（[出す前に確かめること](#出す前に確かめること)）
6. **コミットしてプッシュし、[PR](#pr) を作る**：確認した結果を本文にまとめ、末尾に `Closes #番号` を書く（マージすると Issue が閉じる）
7. **CI を通す**：CI が全部通るまで、直して push し直す（PR で動く CI の中身は [CI の方針](#ci-の方針)）
8. **main に自動でマージする**：CI が全部通った PR を、仕組みが squash で main にマージし、ブランチを消す

- main に直接 push しない。main への変更は、すべて Issue・PR・CI を通す
- 大きな変更は、先に分け方を決めて、分けたものごとに Issue を作る
- あとに回すことは、回すと決めたその場で Issue にする。PR の説明に書くだけで終わらせない
- 大事なことを決めたら、同じ PR で ADR を足す（[adr/](../adr/README.md)）
- コードを変えたら、対応する文書も同じ PR で直す（[文書の一覧：決まり](../README.md#鮮度の決まり)）

### コードを変えるたびに設計を見直す

利用者から個別に指示がなくても、実装前と PR 前に必ず見直す。

- **実装前**に、変更箇所の呼び出し元と似た処理を調べる。既存の処理の再利用や置き換えで済むか、一つの関数やファイルに責務が集中しないかを確かめる
- **PR 前**に差分を読み直し、不要になったコードや分岐、重複、使われていない抽象化、互換性のために残した処理を点検する。公開契約、保存済みデータ、互換性の要件を確認し、不要と判断できるものだけを取り除く
- 今の Issue に直結する小さな整理は、保つべき振る舞いをテストで押さえてから同じ PR で行い、整理の前後で確認する。広範囲に及ぶ整理や独立した課題は、その場で別の Issue を起票し、PR から参照する

行数を減らすことを目標にしない。不要な分割や抽象化は避け、整理する理由がなければ形だけのリファクタリングはしない。

### CI の方針

CI の料金を抑えつつ、意図しない壊れ方を見逃さないように、動かすものを場面で分ける。テストの種類と影響のあるテストの選び方は [テストの方針](testing.md)。仕組みは基本設計で決めて作る（2026-12-12 に本人と合意）。

| 場面 | 動かすもの | ねらい |
|---|---|---|
| 文書だけの変更（`docs/` の下か `.md` だけ） | CI を動かさない（PR の決まりの検査のような軽いものは残すかを基本設計で決める） | 文書の変更に料金をかけない |
| PR | lint・型検査と、変えたファイルから import のつながりで届くテスト（影響のあるテスト）。最低限の大事なテスト（煙のテスト）は、影響に関係なく毎回動かす | 料金を抑えつつ、壊れたコードが main に入るのを PR で止める |
| main にマージしたあと | テストを全部 | 影響のあるテストだけでは見えない、意図しない壊れ方を拾う |

- main で全部のテストが落ちたら、その場で Issue を起票して直す（[直すときの手順](#直すときの手順)）
- 影響のあるテストの選び方（import のつながりの取り方・設定や共通の部品を変えたときは全部にするか）は、基本設計で決める。このシステム自身のコードの地図を使えるかもしれない
- 同じブランチの古い実行は取り消す（concurrency の cancel-in-progress）。依存は uv のキャッシュを使う
- 並べて出した PR が何度も CI を動かさないように、自動マージは 1 本ずつ順に進める（Textbook Creator で 2026-12-09 に Actions の無料の分を使い切った経緯がある）

### ある仕組み

| 仕組み | すること | 場所 |
|---|---|---|
| PR の決まりの検査 | ブランチ名の形（`<type>/<Issue 番号>-<英小文字のケバブケース>`）、タイトルが Conventional Commits の形、本文の `Closes #番号`、ブランチ名の番号が Closes に入っていること、その Issue があって開いていることを確かめ、外れたら落とす。文書だけの PR でも回す（[ADR 0021](../adr/0021-pr-rules-on-every-pr.md)） | [pr-rules.yml](../../.github/workflows/pr-rules.yml)・[tools/pr_rules/](../../tools/pr_rules/src/pr_rules/rules.py) |
| 文書の鮮度 | 文書でないファイル（テストと lock を除く）を変えたのに、`docs/` の下も `.md` も直していない PR を落とす。直さなくてよいときは PR の本文に `文書の変更なし：<理由>` を書く | [pr-rules.yml](../../.github/workflows/pr-rules.yml)・[freshness.py](../../tools/pr_rules/src/pr_rules/freshness.py) |
| 秘密の値と個人のメール | PR のコミットの作者とコミッターのメールが noreply でないか、PR で足した行に秘密の値の形（GitHub・Anthropic・AWS などのトークン、秘密鍵）か、許した形でないメールアドレスがあれば落とす。見つけた値はログに出さない（[ADR 0029](../adr/0029-leak-check.md)） | [pr-rules.yml](../../.github/workflows/pr-rules.yml)・[leaks.py](../../tools/pr_rules/src/pr_rules/leaks.py) |
| 自動マージ | ci か pr-rules が PR で終わるたびに、head のチェックが全部通っていれば squash でマージし、ブランチを消す。待つのは pr-rules と、コードを変えた PR では ci も。もとの workflow が落ちたときは動かない（[ADR 0028](../adr/0028-fewer-actions-minutes.md)）。下書きはマージしない。マージのあとに main で ci を動かす（[ADR 0022](../adr/0022-automerge-by-workflow-run.md)） | [automerge.yml](../../.github/workflows/automerge.yml)・[automerge.py](../../tools/pr_rules/src/pr_rules/automerge.py) |

### まだ無い仕組み（基本設計で決めて作る）

次の仕組みは、Textbook Creator・Application Creator と同じ考え方で、最初のコードと一緒に作る。できるまでは、同じことを手で確かめる。

| 仕組み | すること | 参考 |
|---|---|---|
| CI（GitHub Actions） | 影響のあるテストだけを選ぶ仕組みと、main のあとの全部のテストの分け方（[テストの方針](testing.md#4-影響のあるテストの選び方)）。今の [ci.yml](../../.github/workflows/ci.yml) は、1 つのジョブ `ci` で、製品のコード（ruff・mypy・import-linter・テスト）と、`spikes/*/`・`tools/*/` ごと（ruff とテスト）を全部回す。ジョブは 1 分に切り上げて数えるので、短いジョブは分けない（[ADR 0028](../adr/0028-fewer-actions-minutes.md)）。文書だけの変更では動かない | Textbook Creator の `.github/workflows/ci.yml` |

## コミットの作者のメール

いずれ公開のリポジトリにするので、コミットに個人のメールアドレスを入れない。作業する場所ごとに、作者のメールを GitHub の noreply にする。PR の検査でも落とす（[ADR 0029](../adr/0029-leak-check.md)）。

```sh
git config user.name hirahirapappa
git config user.email 77101897+hrt-0522@users.noreply.github.com
```

Claude が作るコミットは `noreply@anthropic.com` でもよい。過去のコミットの履歴は書き換えない。

## コミットのメッセージ

コミットのメッセージと PR のタイトルは、[Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/) にそろえる。

```text
<type>(<scope>): <要約>

<本文（なくてもよい）>

<フッター（なくてもよい）>
```

- **type**：必ず書く。下の表から選ぶ
- **scope**：なくてもよい。書くなら、変えた場所の名前（コードの構成が決まったら表を足す）
- **要約**：日本語で、何をしたかを 1 行で書く。「〜する」の形にする
- **本文**：要約の後に 1 行空けて、理由や細かい変更を書く
- **フッター**：本文の後に 1 行空けて書く。互換性を壊す変更の `BREAKING CHANGE:`、`Co-Authored-By:` など

| type | 使うとき |
|---|---|
| feat | 新しい機能を足す |
| fix | 不具合を直す |
| refactor | 振る舞いを変えずに、構成や書き方を変える |
| perf | 速くする・LLM の利用を減らす |
| docs | 文書だけを変える |
| test | テストだけを足す・直す |
| ci | CI（`.github/workflows`）を変える |
| build | 依存（`pyproject.toml`・`uv.lock` など）やビルドの仕組みを変える |
| chore | 上のどれにも当たらない片付け |

- 1 つのコミットが 2 つの type にまたがるなら、分ける
- 互換性を壊す変更（地図の保存の形・API・コマンドの使い方が変わるなど）は、type の後に `!` を付け、フッターに `BREAKING CHANGE:` と移行の仕方を書く

```text
feat(indexer): FastAPI のルートを入口として見つける
fix(navigator): 段 1 で例外の分岐が抜けないようにする
docs: 開発の約束を docs/development/contributing.md に書く
```

## ブランチ名

```text
<type>/<Issue 番号>-<英語のケバブケース>
```

- type はコミットと同じもの（例：`feat/12-fastapi-routes`、`fix/20-missing-branch`、`docs/1-contributing`）
- main から切り、1 つのブランチで 1 つの PR にする

## PR

- **タイトル**：コミットと同じ Conventional Commits の形（`<type>(<scope>): <要約>`）。squash でマージするので、PR のタイトルがそのまま main のコミットのメッセージになる
- **本文**：何を変えたか、なぜか、どう確かめたかを書く。最後に `Closes #番号` を書く
  - コードを変えたら、設計を見直して整理した点を簡潔に書く。整理を見送った場合は理由を、別の Issue に分けた場合はその番号も記す
  - 機能の追加や不具合の修正では実装前にテストが落ち、実装後に通ったことを記す。振る舞いを保つ整理では前後で通ったテストを記す
- **マージ**：CI が全部通ってから、自動で squash マージする。手でマージしない

## 出す前に確かめること

コードを変えたら、[設計の見直し](#コードを変えるたびに設計を見直す)で見つけた不要な処理が差分に残っていないか、整理の前後で同じテストが通ったかを確認する。

変更箇所に応じて次の検査を手元で回してから push する。文書だけの変更では、テストは不要。

製品のコード（リポジトリの根）では、次を回す。

```sh
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run lint-imports
uv run pytest -q
```

画面（`clients/web/`）を変えたら、そのフォルダで次も回す。

```sh
npm ci
npm run typecheck
npm test
```


スパイク（`spikes/<名前>/`）と開発の道具（`tools/<名前>/`）では、そのフォルダで次を回す。

```sh
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run pytest -q
```
