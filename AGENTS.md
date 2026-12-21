# Tansaku：Codex 向けの入口

このファイルは、Codex がこのリポジトリで作業するときの指示。開発手順の正本は `docs/development/contributing.md`、テストの正本は `docs/development/testing.md`。

## 作業を始める前

- 依頼の目的と変更範囲を理解してから、ファイル変更や GitHub の Issue・PR 作成を始める
- 目的を変える解釈が複数あるときは、外部状態を変える前に利用者へ確認する
- `git status --short --branch` を確認し、利用者の変更や未追跡ファイルには触れない
- 説明、調査、レビューだけの依頼では、明示されない限り Issue・ブランチ・ファイル変更を作らない
- 作業メモ、レポート、一時ファイルなど、製品に不要なものをリポジトリへ残さない

## 変更するときの必須手順

1. どの変更も、先に GitHub Issue を作る
2. `main` から `<type>/<Issue 番号>-<英小文字のケバブケース>` のブランチを作る
3. コードを変えるたびに、利用者の指示を待たず、実装前と PR 前に[設計を見直す](docs/development/contributing.md#コードを変えるたびに設計を見直す)
   - 振る舞いを変えるときは、先に単体テストを書き、変更前に失敗することを確かめる。振る舞いを保つ整理では、同じテストが前後で通ることを確かめる
4. 実装し、関係する文書も同じ変更で更新する
5. `docs/development/contributing.md` の「出す前に確かめること」を実行する
6. Conventional Commits の形でコミットし、ブランチを push する
7. コードを変えたら PR 本文に見直しの結果を簡潔に記す。どの PR も末尾に `Closes #<Issue 番号>` を書く
8. CI が通るまで直す。マージは GitHub の仕組みに任せ、手でマージしない

- `main` に直接 push しない
- 1 Issue・1 ブランチ・1 PR にする
- ブランチの `type` は `feat`、`fix`、`refactor`、`perf`、`docs`、`test`、`ci`、`build`、`chore` のいずれか
- コミットと PR のタイトルは `<type>(<scope>): <日本語の要約>`。`scope` は省略できる
- 大事な設計判断をしたら ADR を追加する

## 出す前の主な検査

製品の Python コードを変えたときは、リポジトリの根で実行する。

```sh
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run lint-imports
uv run pytest -q
```

Web、Desktop、スパイク、開発の道具を変えたときは、各場所の手順も実行する。詳細は `docs/development/contributing.md` と、対象に近い設計文書を読む。

## 文書の役割

- `AGENTS.md`：Codex 向けの指示
- `CLAUDE.md`：Claude 向けの指示。依頼されていない変更をしない
- `docs/`：人と AI が読む製品文書の正本
