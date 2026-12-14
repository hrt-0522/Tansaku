---
title: アプリ（Tansaku Desktop）と裏のサーバー（Tansaku Engine）に分け、アプリが Engine を起こす
kicker: ADR 0056
lead: Docker Desktop と Docker Engine のように分ける。使う人は Tansaku のアプリを 1 つ開くだけでよい。アプリは裏で Engine を起こし、画面を自分の窓に出す。CLI・MCP・VS Code の拡張も同じ Engine を使う。
meta: 2026-12-14・Issue #225
---

## 背景

今の Tansaku は、サーバー（`tansaku serve`）を立て、ブラウザで `http://127.0.0.1:8780/` を開いて使う。MacBook では launchd の常駐サーバー（ADR 0039）で動かしている。この形には次の困りごとがある。

- 使う人が、サーバーを立てる・番号を覚える・ブラウザを開く、を自分でしなければならない。ほかの人に配れる形ではない
- ブラウザの中からは、OS の機能を直接使えない。フォルダを選ぶ窓は、サーバーが osascript で出す回避策にしている（ADR 0047）。このため、macOS の許可を求める表示が何度も出た
- 常駐サーバーは開発用のクローンから動いている。開発と、使うための版が分かれていない

本人と相談し、Docker Desktop と Docker Engine の分け方にならうと決めた（2026-12-14）。ブラウザでは限界があるという本人の考えによる。

## 決めたこと

### 2 つに分ける

| もの | 中身 | すること |
|---|---|---|
| Tansaku Engine | 今のサーバー（Python・DuckDB・Agent SDK）。`tansaku engine` で起きる | 地図を作る・覚える・API を出す・Claude を呼ぶ・画面のファイルを配る |
| Tansaku Desktop | Tauri（v2）のアプリ。窓の中身は今の React の画面（`clients/web`）をそのまま使う | Engine を起こして止める・画面を自分の窓に出す・フォルダを選ぶ窓など、OS の機能を出す |

- Engine は Desktop が無くても動く（`tansaku engine` を手で起こす）。CLI・MCP・VS Code の拡張は、この Engine の API を呼ぶ（ADR 0015 のまま）
- LLM を呼ぶのは Engine だけ（ADR 0015）。認証はこれまでどおり、画面で入れる setup token か API キーを、Engine が OS のキーチェーンに残す（ADR 0034）。OS の Claude のログインは使わない

### Desktop が Engine を起こす（サイドカー）

1. Desktop は、データの置き場の `engine.json` を読む。書かれた Engine が動いていて、合い言葉で `/api/health` に答えれば、それを使う
2. 無ければ、アプリの中に入れた Engine を子のプロセスとして起こす
3. Engine は 127.0.0.1 の空いている番号を自分で取り、準備ができたら標準出力に 1 行（`{"event": "ready", "port": …}`）で知らせる
4. Desktop は、その番号の画面を自分の窓に出す
5. Desktop を終えると、自分で起こした Engine を止める。Desktop が落ちても、Engine は標準入力が閉じたことで気づいて止まる

### Engine の守り

- 待つのは 127.0.0.1 だけ（今のまま）
- 起動ごとに合い言葉（ランダムなトークン）を作る。`/api` はこれが無いと 401 で断る。手元のほかのプログラムや、ブラウザで開いたほかのサイトから地図を読ませないため
  - Desktop の窓は、最初に `/session?token=…` を開いてクッキー（HttpOnly・SameSite=Strict）を受け取る
  - CLI・MCP は `engine.json` からトークンを読み、ヘッダー `Authorization: Bearer …` で送る
- `Host` が `127.0.0.1` か `localhost` でない要求は断る（DNS の付け替えでブラウザから入られないため）
- `engine.json` は、置き場に本人だけが読める形（0600）で書き、Engine が止まるときに消す。同じ置き場で Engine は 1 つだけ（DuckDB を 2 つのプロセスで開くと書けないため）
- 開発用の `tansaku serve` は今のまま（番号を決めて待ち、トークンは使わない）

### データの置き場

- Desktop から起きた Engine の置き場は、Mac では `~/Library/Application Support/Tansaku`。決め方は ADR 0043 の順に、アプリとして動くときの既定を足す
- 今の常駐サーバーの置き場（開発用のクローンの `data/`）から、地図・ワークスペース・解説・読んだ記録を一度だけ移す手順を運用の手順に書く

### まとめ方

- Engine は PyInstaller で、Python ごと 1 つのフォルダにまとめる（DuckDB・tree-sitter・keyring・Agent SDK が持つ `claude` の実行ファイルも入れる）。1 つのファイルにすると起動のたびに展開して遅いので、フォルダのまま `.app` の中に入れる
- 画面は Engine と一緒に入れる（Engine が配る）。Desktop が表示するのは Engine の画面なので、画面と API の版がずれない
- まとめる手順は 1 つの道具（`tools/desktop_build/`）にし、手順の順番を単体テストで確かめる
- `.app` は今は本人の Mac で作る。CI では作らない（macOS の CI は分の数え方が 10 倍で、料金がかかる。ADR 0028）。Desktop の Rust のうち、Engine とつなぐ部分は Tauri に頼らない小さな箱に分け、CI の Linux で単体テストを回す

### 署名と配り方

- 本人の Mac で使う間は、自分で作った `.app` をその場の署名（ad-hoc）で動かす
- ほかの人に配る前に、Apple の Developer ID で署名し、公証（notarization）する。Apple Developer Program への登録は本人にしかできないので、そのときに頼む（Issue #229）。自動の更新も、そのときに決める

### 今の常駐サーバー（launchd）との関係

- Desktop が使えるようになったら、MacBook の常駐サーバー（8780）は外す。アプリを開けば Engine が起きるので、常に動かしておく必要がなくなる
- 外したあとも、`tools/macos_service/` は残す。Desktop を使わず、Engine を常に動かしておきたい人のための道具とし、`tansaku engine` を起こす形に合わせる
- 開発では、これまでどおり `tansaku serve`（8765）と `npm run dev` を使う

## 選ばなかったもの

- **ブラウザのまま使い続ける**：OS の機能を使えず、サーバーを立てる手間も残る
- **Electron**：Node と Chromium を丸ごと入れるので大きい（100 MB を超える）。Tauri は OS の WebView を使うので小さい。Rust は本人が学びたい方向とも合う
- **画面を Desktop に入れ、Engine には API だけを置く**：Desktop と Engine の版がずれうる。CLI だけの人がブラウザで画面を見る道もなくなる
- **Engine を 1 つのファイル（PyInstaller の onefile）にする**：起動のたびに一時フォルダへ展開するので、開くのが数秒遅くなる
- **Engine を Rust で書き直す**：今の Python の資産（tree-sitter の読み方・DuckDB の手順・Agent SDK）を捨てることになる
- **決まった番号（8780）で待つ**：ほかのものと番号がぶつかると起きられない。2 つの版を並べても動かせない

## 理由

- 使う人の手間を「アプリを開く」1 つにできる。Docker と同じ形なので、分け方を説明しやすい
- Engine を分けておけば、CLI・MCP・VS Code の拡張が同じ答えを返す（ADR 0015）
- OS の機能（フォルダを選ぶ窓など）をアプリから正面から使える。osascript の回避策と、許可の表示が要らなくなる

## 影響

- API：`/session`（合い言葉をクッキーにする）を足す。`tansaku engine` のときは `/api` に合い言葉が要る。[API](../design/api.md) に書く
- 画面：アプリの中で動くときは、「フォルダを選ぶ」でアプリの選択の窓を出す。ブラウザのときは今の形（ADR 0046・0047）
- 文書：[入口ごと：Desktop](../design/clients/desktop.md) を足し、[配置](../architecture/deployment.md) と [運用の手順](../operations/runbook.md) を直す
- Issue：設計 #225、Engine の起動口 #226、Desktop の土台 #227、まとめて `.app` を作る道具 #228、署名と公証 #229
