---
title: 章の解説を頼むとき、関数が使うクラスの定義もプログラムで引いて渡す
kicker: ADR 0065
lead: 頼む関数の本文に出てくる名前を、そのモジュールから見える地図のクラスに結び、定義の本文を添える。受け取るもの・返すものを項目まで具体的に書かせる。
meta: 2026-12-15・Issue #267
---

## 背景

章の解説を頼むとき、渡していたのは各ステップの関数の本文だけだった。
その関数が使う型・モデルの定義（例：`UserCreate` の項目）は渡していなかった。
だから解説は「何を受け取り、何を返すか」を具体的に書けなかった。

## 決めたこと

- 頼む関数の本文に出てくる名前を、プログラムで地図のクラスに結ぶ（`application/usecases/definitions.py`）。結ぶのは次の 3 つだけ。当て推量はしない
  - 同じモジュールにあるクラス
  - モジュールが import したクラス
  - import したモジュールを通した名前（`models.User`）
- 結べたクラスの定義の本文（40 行まで）を、章の材料に `definitions` として添える。出てくる順に、1 回の頼みで 12 個まで。超えた数は `definitions_omitted` で出す
- ソースを送らない設定のリポジトリには添えない
- 頼み方の文で、定義を見て項目まで具体的に書くよう頼む。narrator-10 に上げる
- 前のバージョンの指紋は、`definitions` を足す前の材料で作る。作り直しの間も、前の解説を出す（ADR 0061）

## 結果

template の 34 章で、1 章に平均 1.5 個の定義が添わる（例：POST /users/signup に UserRegister・UserCreate・User）。
型の別名（`SessionDep` など、Annotated で作ったもの）は、まだ結ばない。

## 追記（Issue #270）

実物を見て、2 つ足した。narrator-11 に上げる。narrator-10 の指紋は、足す前の材料（`via` の付かない定義だけ）で作る。

- 親クラス：渡すクラスの `class X(A, B)` の A・B を、そのクラスのモジュールから見える名前で結び、3 段までたどる（`via: base`）。`UserCreate(UserBase)` の email は `UserBase` にある
- 型の別名：import した名前が地図の点でなく、モジュールの上の段の代入なら、その文（8 行まで）を渡す（`via: alias`）。例：`SessionDep = Annotated[Session, Depends(get_db)]`

template の「POST /users/signup」の章には、`SessionDep`・`UserRegister`・`UserCreate`・`UserBase`・`User` が添わる。
