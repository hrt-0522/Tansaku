---
title: 入口ごと：Web
kicker: TANSAKU · Web
lead: ブラウザの画面。サーバーの API だけを呼ぶ。画面の構成は「画面」の文書、ここは作り方と動かし方。
numbered: true
meta:
  - [型, 詳細設計（入口ごと）]
  - [関係する文書, '[画面](../ui.md)・[API](../api.md)・[ADR 0033](../../adr/0033-web-client-tech.md)']
  - [コード, '`clients/web/`']
---

## 1. 動かし方

```sh
cd clients/web
npm ci
npm run build                 # src/tansaku/entrypoints/server/web/ に作る（リポジトリには入れない）
cd ../..
uv run tansaku serve          # http://127.0.0.1:8765 で画面と API を出す
```

ずっと動かしておくときは [運用の手順](../../operations/runbook.md)（http://127.0.0.1:8780）。画面を直しながら見るときは、`uv run tansaku serve` を立てたまま `npm run dev` を使う（`/api` をサーバーへ回す）。

## 2. 作り

| 場所 | すること |
|---|---|
| `src/api.ts` | API の型と呼び出し。画面はここだけを通してサーバーを呼ぶ |
| `src/route.ts` | 画面の状態（地図・見方・入口・段）と URL の `#` を行き来する |
| `src/flowTree.ts` | 流れの行を、呼ぶ先の下に呼ばれる先を並べた木にする。同じ点は 1 回だけ開く |
| `src/components/` | 上の帯（地図の数）・左の見方・右のチャット・「ほか N 件」・ファイルと行 |
| `src/views/` | ロードマップの教科書（CourseView。Issue #146）、問題モード（GuideView）、コードを読むエディター（CodeView）、届かない関数・結べない呼び出しの一覧（GapsView）、資料の見方（ロードマップ・アーキテクチャ・機能一覧・エントリーポイント・処理フロー・入出力）、最初の画面 |
| `src/nativeDialog.ts` | アプリ（Desktop）の中で動くときだけ、アプリの選択の窓でフォルダを選ぶ（`window.__TAURI__`。ADR 0056）。ブラウザでは今の `/api/fs/choose` |
| `public/favicon.svg` | タブのファビコン。虫めがねの中に、つながった点（地図）を描く。色は画面の青（`--accent`） |

- 入出力と依存関係は、入口自身の戻り値の型注釈・`response_model`・`raise` を元の行と一緒に出す。`response_model` の行には `methods` と `path` がそろうときだけ `GET /users` のように表示する。旧サーバーで `outputs` が無い場合もほかの項目は表示する
- 一覧はサーバーが返す `total` と `items` で出し、残りは「ほか N 件」で開く。画面は自分で落とさない
- 段はサーバーが絞る。外の呼び出しは既定で畳み、数を出す。段 1 で飛ばした点は「経由」と出す
- ガイドの進み具合・答え・たどった道（鍵 `guide`）と、入口のえらび方の「読んだ」の印（鍵 `roadmap.read`）、ロードマップの読み終えた章（鍵 `course.read`）は、サーバーの progress の API に残す（`src/useProgress.ts`、Issue #115）。前にブラウザ（localStorage）へ残した記録は、サーバーに無ければ一度だけ移して消す。ペインの幅とチャットの開け閉めはブラウザに残す
- 関数・クラスの中身は `src/components/Inside.tsx`（`FunctionInside`・`ClassInside`）。`CodeView` の「この関数」の欄と、入れ子の定義の一覧（`DefList`）から使う
- 裏で作る AI の解説は `src/components/InsightsBar.tsx`（`useInsights` で読み、作っている間は 3 秒おきに読み直す。`AiNote` で印を付けて出す。`InsightSteps` は手順の一覧を `<details>` で出す）。「今は決めない」は、そのタブの間だけ覚える（sessionStorage）

### 自動解説の進捗（Issue #306・#316）

概要・ロードマップ・ガイドで、全体のバーは `progress`、工程ごとのバーは `steps` の各要素の `done` と `total` を使う。たとえば全体が 60 / 61 でも、章の工程は 4 / 114 章と表示する。

- 閉じた状態でも、停止または実行中の工程名と「ステップ6 / 7」、バー、取得済みの件数を出す。開くとサーバー順に 1 から番号を振り、全工程の状態・バー・注記を並べる。再取得時も開閉状態を保つ。
- 完了は満了、待ちは空。実行中で総数が不明か 0 のときは不定表示にする。失敗時は件数を残し、バーを止める。手順がなければ手順欄を省く。

#### ステップ 6 の分割章

[解説 API](../api.md#ステップ-6-の章とパートの進捗) の手順 `chapters` が実行中なら、章数の下に `active_chapters` のうち `total > 1` の章を並べる（[ADR 0077](../../adr/0077-chapter-part-progress.md)）。たとえば「113 / 114 章」の下に「処理中：注文の登録（f2）」と「7 / 18 パート完了」を別のバーで示す。7 は保存済みの再利用分を含む完了数。順不同でそろうため、次に処理する番号は推定しない。

- 手順の開閉にかかわらず、概要欄に各章を一度だけ表示する。章 ID をキーにし、同じ題でも表示と読み上げの両方で区別する。長い章名は折り返し、幅が狭いときは件数をバーの下に置く。
- 分割章がない場合と、旧版で項目がない場合は従来の表示を保つ。実行中の取得に失敗したらパート表示を消し、3 秒ごとに再取得する。再接続・再実行時は最新の応答だけを使い、失敗・完了後に処理中の章を残さない。

## 3. 確かめ方

```sh
npm run typecheck
npm test                       # Vitest と Testing Library
```

CI は、`clients/web/` を変えた PR と main で同じものを回す。

## 4. まだ無いもの

- 段 1 の分岐と段 3、チャットの答えの点を真ん中の画面で光らせる
- 画面の中のコードの表示（U-03 と一緒に決める）
