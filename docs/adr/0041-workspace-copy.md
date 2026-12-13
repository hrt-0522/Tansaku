---
title: ADR 0041：取り込み元をワークスペースにコピーしてから読み、Git の URL も受ける
status: accepted
date: 2026-12-14
---

## 背景

サーバーと CLI は、渡された手元のフォルダを直接読んでいた。Git の URL（FR-IN-02）と非公開のリポジトリ（FR-IN-03）は読めなかった。直接読むと、`.env` のような追跡していない秘密のファイルも読む役の目の前に出る。何を読んで何を読まないかが、フォルダの中身次第になる。

## 決めたこと

- 取り込みの口 `RepositorySource.prepare(spec) -> Workspace` を足す。読む役は、Tansaku が持つ作業フォルダ（ワークスペース）だけを読む。元は書き換えない
- 取り込み元の文字列は、プログラムが Git の URL か手元のフォルダに分ける（`domain/intake.py` の `classify_source`）。URL は `https://`・`ssh://`・`user@host:path` の形だけ受け、鍵入りの URL・`-` で始まるもの・空白・制御文字・`..` を断る（ADR 0020）
- Git の URL：置き場の裸のリポジトリに、選んだ ref（ブランチ・タグ・40 文字のコミット。無ければ既定のブランチ）を `--depth 1` で fetch する。2 回目からは同じリポジトリに fetch し直して新しくする。checkout はせず、`ls-tree` と `cat-file` でファイルを読んでワークスペースに書く（filter・LFS・hook が動く場面を作らない）
- 手元のフォルダ：git の作業ツリーなら、git の決まりで選ぶ（追跡しているファイルと、`.gitignore` に入っていない新しいファイル）。中身は作業ツリーから読むので書きかけの変更も入る。git でなければ歩いて選び、読まないフォルダ（`.venv`・`node_modules`・点で始まるフォルダなど）を除く
- どちらも同じ除く決まりに通す：秘密らしい名前（`.env*`（`.env.example` などは残す）・鍵・証明書・`credentials.json`・`*.tfstate` など）、大きすぎるファイル（5 MiB 超）、バイナリ（頭に NUL）、リンク、submodule。除いたものは理由ごとの数と例を `origin.excluded`・`origin.samples` で返し、黙って落とさない
- git はユーザーとシステムの設定を読まず、`core.hooksPath`・`core.fsmonitor`・`credential.helper`・submodule を切り、許す仕組み（`protocol.*.allow`）を https と ssh だけにする。引数の配列で呼び、URL と ref の前に `--end-of-options` を置く
- 非公開のリポジトリの鍵はホストごとに OS のキーチェーンに置く（`/api/settings/git`。末尾 4 文字だけ返す）。取り込みのときだけ、git の子のプロセスの環境（`GIT_CONFIG_*` の `http.<host>.extraheader`）に入れる。URL・コマンドの引数・`.git/config`・地図・ログには残さない。ssh は手元の ssh の鍵（エージェント）を使う
- 置き場は地図の置き場の `workspaces/`。1 つのワークスペースは 1 GiB・20 万ファイルまで、全体は 10 GiB まで。超えたら長く使っていないものから消す
- 地図の鍵の「リポジトリ」は出どころにする（手元は元の絶対パス、Git は `git:<ホスト>/<パス>`）。コミットの欄は今まで通りワークスペースの中身の指紋（ADR 0026）。地図の id は、手元は元のフォルダ、Git は（リポジトリ・ref）から決まる

## 選ばなかったもの

- 手元のフォルダも `git clone` する：コミットしたものしか入らず、書きかけの変更が地図から抜ける。git の選び方（`ls-files`）だけを借り、中身は作業ツリーから読む
- そのまま直接読む：除く決まりがフォルダの中身次第になり、秘密のファイルが読む役に見える
- Git で checkout してから読む：`.gitattributes` の filter や LFS が動く場面が残る
- 鍵を URL に埋める・認証の助け（credential helper）に任せる：`.git/config`・プロセスの一覧・ログに残りうる。手元の設定次第で振る舞いが変わる

## 理由

抜けを出さないことと、対象のコードを動かさず鍵を残さないことの両方を、プログラムの決まりで守れる。何を除いたかを数で返すので、抜けたのか除いたのかを利用者が見分けられる。

## 影響

- 取り込むたびにワークスペースへ書き直す（このリポジトリで 1 秒ほど）。地図は中身の指紋が同じなら使い回す
- 元のフォルダのパスとワークスペースのパスが違う。API の `root` はワークスペース、`origin.source` は渡したもの
- 短いコミットの id は受けない（浅い fetch では解けない）。40 文字で渡す
- ワークスペースの古い ref の分は、全体の上限まで残る

## 出典

- Issue #94・[セキュリティ](../design/security.md)・[API](../design/api.md)・[ADR 0020](0020-safe-fetch.md)・[ADR 0026](0026-map-cache-by-content.md)
