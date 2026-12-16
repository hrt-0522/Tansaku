# Tansaku（探索）：Claude Code 向けの入口

リポジトリを渡すと、機能ごとの処理の流れを、抜けなく、少しずつ見せる AI エージェントのシステム。Python の Engine、Web と Desktop のクライアント、開発の道具がある。現在の見通しは `docs/product/roadmap/README.md` を正本にする。

## 作業を始めるとき

1. リポジトリの根で `git status --short --branch` を実行し、利用者の変更には触れない
2. 対応する GitHub Issue があることを確かめ、`<type>/<Issue 番号>-<英小文字のケバブケース>` のブランチで作業する
3. Python を変えるなら、最初に `uv sync --locked` を実行する
4. Web を変えるなら、`clients/web/` で `npm ci` を実行する
5. コードを変えるときは、先に単体テストを追加して失敗を確かめる

`.claude/settings.json` は、標準の検査コマンドだけを承認なしで実行できるようにする。個人用の許可は `.claude/settings.local.json` に置き、Git には入れない。秘密の値を含む `.env` は読まない。

## 最初に読むもの

| もの | 場所 | 読み手 |
|---|---|---|
| 文書の決まりと目次（32 本の標準の型） | `docs/README.md` | 人と AI |
| 企画書 | `docs/product/proposal.md` | 人と AI（確定 v1.0） |
| 要件定義書 | `docs/product/requirements.md`（利用者と関係者・品質・制約は同じフォルダの別の文書） | 人と AI（確定 v1.0） |
| 開発の約束 | `docs/development/contributing.md` | 人と AI |
| 設計判断の記録 | `docs/adr/README.md` | 人と AI |

## 文書の約束

- 人と AI が読む文書は md が正本（`docs/` の下。種類ごとのフォルダ：product・architecture・design・development・operations・adr・spikes）。スパイクのコードは `spikes/<名前>/`、開発の道具（PR の決まりの検査など）は `tools/<名前>/`。AI が読むだけの文書は `notes/` に md で置く
- 人に見せる文書は平易な日本語で、1 文を短く
- 設計の判断をしたら、その PR で `docs/adr/NNNN-<名前>.md` を 1 枚足し、一覧に 1 行足す。書いたら消さず、変えるときは新しい 1 枚を足す
- 文書の鮮度：コードを変えた PR は、対応する文書も同じ PR で直す
- 目次（`docs/README.md`）の「場所」の列は、ある・まだ・要らない のどれかを必ず書く

## 絶対に守ること（要件定義書より）

- 抜けを出さない。地図に無いことを足さない。LLM が足したものには印を付ける
- 決まった手順はプログラムに。LLM は判断と言葉にすることだけ
- 対象のコードは動かさない。鍵を地図とログに残さない

## 開発の約束（絶対に守る。詳しくは `docs/development/contributing.md`）

- **どの変更も Issue を起票してから始める**。文書だけの小さな変更でも飛ばさない
- 進め方：Issue → ブランチ（`<type>/<Issue 番号>-<名前>`）→ 単体テストを先に書いて落ちることを確かめる → 実装 → 手元で確かめる → PR（`Closes #N`）→ CI → main に自動で squash マージ。手順を飛ばさない
- main に直接 push しない
- コミットのメッセージと PR のタイトルは Conventional Commits（`<type>(<scope>): <要約>`、要約は日本語）

## 出す前の検査

Python と製品コードを変えたら、リポジトリの根で次を実行する。

```sh
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run lint-imports
uv run pytest -q
```

Web を変えたら `clients/web/` で `npm run typecheck` と `npm test`、Rust を変えたら対象の crate で `cargo fmt --check` と `cargo test` も実行する。
