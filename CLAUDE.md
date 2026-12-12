# Code Reading Assistant（AI 向けの入口）

リポジトリを渡すと、機能ごとの処理の流れを、抜けなく、少しずつ見せる AI エージェントのシステム。今は基本設計の段（企画書と要件定義書は v1.0 で確定。スパイクの結果は `docs/spikes/`）。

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
