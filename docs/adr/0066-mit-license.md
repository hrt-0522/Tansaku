---
title: リポジトリを MIT ライセンスで公開する
kicker: ADR 0066
lead: 公開に向けて、ライセンスを MIT にする。著作者の名は GitHub のログイン名 hrt-0522 とし、個人のメールは書かない。
meta: 2026-12-15・Issue #272
---

## 背景

リポジトリを public にする。
ライセンスが無いと、他の人は使うことも直すこともできない。

## 決めたこと

- ライセンスは MIT にする（利用者が決めた）。本文はリポジトリの直下の `LICENSE`
- 著作者の名は `hrt-0522` とする。個人のメールは書かない
- `pyproject.toml`・`clients/web/package.json`・`clients/desktop/src-tauri/Cargo.toml` にも `MIT` と書く。そろっていることは `tests/unit/test_license.py` で確かめる
- 公開の前に、全コミット履歴（PR の参照も含む）を gitleaks で調べた。秘密の値は無かった。過去のコミットにある個人のメールは、書き換えない（利用者が決めた）

## 結果

だれでも、著作権の表示とライセンスの文を残せば、使う・直す・配ることができる。
使っている部品のライセンスの一覧（`development/dependencies.md`）は、まだ無い。
