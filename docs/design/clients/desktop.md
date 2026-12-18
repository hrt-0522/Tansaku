---
title: 入口ごと：Desktop
kicker: TANSAKU · Desktop
lead: Mac のアプリ（Tansaku Desktop）。開くと裏で Engine を起こし、Web と同じ画面を自分の窓に出す。ここは作りと、Engine とのつなぎ方。
numbered: true
meta:
  - [型, 詳細設計（入口ごと）]
  - [関係する文書, '[ADR 0056](../../adr/0056-desktop-and-engine.md)・[Web](web.md)・[API](../api.md)・[配置](../../architecture/deployment.md)']
  - [コード, '`clients/desktop/`（アプリ）・`src/tansaku/entrypoints/engine/`（Engine の起動口）・`tools/desktop_build/`（まとめる道具）']
---

## 1. 全体

```text
Tansaku.app
├─ Desktop（Tauri、Rust）            … 窓・メニュー・フォルダを選ぶ窓
│    └─ 子のプロセスとして起こす
└─ Resources/engine/tansaku-engine   … Engine（PyInstaller でまとめた Python）
       ├─ API（/api/…）
       └─ 画面のファイル（clients/web を作ったもの）
```

使う人がすることは、アプリを開くことだけ。番号やサーバーを意識しない。

## 2. 起動の順番

| 順 | Desktop | Engine |
|---|---|---|
| 1 | データの置き場の `engine.json` を読む。動いている Engine が合い言葉で `/api/health` に答えれば 5 へ | ― |
| 2 | `tansaku-engine engine --data-dir <置き場>` を子として起こす。標準入力はつないだままにする | 置き場に動いている Engine があれば、理由を出して止まる |
| 3 | ― | 127.0.0.1 の空いている番号を取り、合い言葉を作り、`engine.json` を書く |
| 4 | 標準出力の `{"event": "ready", "port": …, "token": …}` を待つ（60 秒で打ち切り、窓に理由を出す） | 待ち始めたら、その 1 行を出す |
| 5 | 窓に `http://127.0.0.1:<番号>/session?token=<合い言葉>` を開く | クッキーを渡し、`/` へ送る |
| 6 | 終えるとき、自分で起こした Engine に止まるよう伝え、5 秒待って止まらなければ切る | 止まるとき `engine.json` を消す。標準入力が閉じても止まる |

- 起動を待つ間は、窓に「準備しています」とだけ出す。実装の話（Engine・番号）は画面に書かない（画面の言葉の決まり）
- Engine が途中で落ちたときの起こし直しは、まだ無い（アプリを開き直す）

## 3. engine.json

置き場（[データの形](../data.md)）の根に置く。本人だけが読める（0600）。

```json
{"pid": 12345, "port": 51234, "token": "…", "version": "0.0.1", "started_at": "2026-12-14T18:00:00Z"}
```

- 書いた Engine が止まると消える。落ちて残っていても、`pid` が動いていないか、`/api/health` に答えなければ、使わずに上書きする
- CLI・MCP も、これを読んで同じ Engine を使う（あとで。今の CLI は自分の中で地図を作る）

## 4. 合い言葉（トークン）

| 呼ぶもの | 渡し方 |
|---|---|
| Desktop の窓 | 最初に `/session?token=…` を開き、クッキー `tansaku_session`（HttpOnly・SameSite=Strict・Path=/）を受け取る |
| CLI・MCP・VS Code の拡張 | `Authorization: Bearer <token>` |

- `tansaku engine` のときだけ要る。開発用の `tansaku serve` では要らない
- `/session` と画面のファイルは合い言葉なしで出す（画面のファイルに秘密は無い）。`/api/health` は合い言葉が要る（Desktop が「自分の Engine か」を確かめるのに使う）
- `Host` が `127.0.0.1:<番号>` か `localhost:<番号>` でなければ 421 で断る

## 5. OS の機能

| 機能 | アプリの中 | ブラウザ |
|---|---|---|
| フォルダを選ぶ | Tauri の dialog プラグインで、アプリの選択の窓を出す（`window.__TAURI__.dialog.open({directory: true})`） | 今の形（`POST /api/fs/choose`。出せなければ画面の中のフォルダブラウザ） |

- 画面は `window.__TAURI__` があるかで見分ける。画面に Tauri の npm のパッケージは入れない（`withGlobalTauri` で足りる）
- Tauri の許可（capabilities）は、`http://127.0.0.1:*` の窓に `dialog:allow-open` だけを渡す。シェルを動かす許可は画面に渡さない

## 6. 作り（コード）

| 場所 | すること |
|---|---|
| `clients/desktop/src-tauri/` | Tauri のアプリ。起動・窓・終わるときの片付け |
| `clients/desktop/engine-link/` | Engine とのつなぎ方（`engine.json` の読み方・使えるかの決め方・ready の行の読み方）。Tauri に頼らない Rust の箱で、CI の Linux で単体テストを回す |
| `src/tansaku/entrypoints/engine/` | Engine の起動口（番号を取る・合い言葉・`engine.json`・標準入力を見張る・Host の検査） |
| `tools/desktop_build/` | 画面を作る → Engine を PyInstaller でまとめる → Tauri で `.app` を作る、の順番を 1 つにした道具 |

## 7. 開発のときの動かし方

```sh
(cd clients/desktop/engine-link && cargo test --locked)  # つなぎ方の単体テスト（CI でも回す）
cd clients/desktop/src-tauri
cargo tauri icon icons/source.png                     # アイコンを作る（初めの 1 回）
TANSAKU_ENGINE=$PWD/../../../.venv/bin/tansaku cargo tauri dev   # まとめずに、手元の Engine で開く
```

- `engine-link` のテストでは、偽の Engine が要求ヘッダの終端（`\r\n\r\n`）まで最大 2048 バイトを読む。途中で切れたり、上限までに終端が届かなかったりしたらテストを失敗させる。クライアントは応答の先頭 16 バイトで判定して接続を閉じるため、偽の Engine はヘッダと本文をまとめて送り、書き込みの失敗も検出する。
- `TANSAKU_ENGINE` があれば、それを Engine として起こす。無ければアプリの中の `Resources/engine/tansaku-engine`
- データの置き場は Desktop が決めて `--data-dir` で渡す：Mac は `~/Library/Application Support/Tansaku`、ほかは OS のアプリの置き場
- 起こした Engine が準備できなければ（60 秒）、窓に理由を出す。同じ置き場をほかの Tansaku が使っていれば、そう出す

## 8. 作り方と入れ方（本人の Mac）

```sh
uv run --project tools/desktop_build desktop-build build     # clients/desktop/src-tauri/target/release/bundle/macos/Tansaku.app
uv run --project tools/desktop_build desktop-build install   # /Applications に入れる
uv run --project tools/desktop_build desktop-build check     # まとめた Engine が起き、合い言葉で答えるかだけ
uv run --project tools/desktop_build desktop-build scan      # .app に秘密の値が入っていないかだけ
```

- 秘密の値は .app に入れない。Claude の認証（setup token・API キー）と Git の鍵は、使う人の Mac のキーチェーンにだけ残す（ADR 0034）。地図・ワークスペース・`engine.json` も、データの置き場にあり .app の外
- それでも混ざらないように、`build` の最後と `install` の前に、.app の中のファイルを全部読んで確かめる（Issue #247）。探すのは、Anthropic のキー・setup token、GitHub のトークン、AWS のアクセスキー、秘密鍵の形と、入ってはいけないファイル（`.env`・`engine.json`・`maps.duckdb`・`workspaces`・`.netrc`・ssh の鍵・`.claude` など）。見つけたら止め、場所と種類だけを出す（値は出さない）

- `build` の順番：画面を作る → Engine を PyInstaller でフォルダの形にまとめる（`build/desktop/`）→ `src-tauri/engine/` に置き換える → アイコンが無ければ作る → まとめた Engine を一時の置き場で起こして確かめる → Tauri で `.app` を作る。順番は `tools/desktop_build/tests/` で確かめる
- Engine には Agent SDK の実行ファイル `claude` を同梱する。[Codex](../../adr/0071-codex-provider.md) も公式 Python SDK と付属 CLI を同梱し、どちらも別途 CLI の導入は不要。ChatGPT 認証は同梱 CLI がデータ領域の codex で管理する。開発用の `mypy`・`pytest`・`_pytest` は除く
- 地図の一括保存には引き続き PyArrow を使う。[専用フック](../../../tools/desktop_build/hooks/hook-pyarrow.py) で全モジュールとデータの一括収集をやめ、`pyarrow.lib` から必要な共有ライブラリをたどる。PyArrow の使い方や版を変えたら、まとめた Engine で地図を登録し、再起動して読み直すところまで確かめる（`check` だけでは保存を試さない）
- Linux x86_64（Python 3.13.5、PyInstaller 6.22.3）で同じ画面を使い、`build/desktop/dist/tansaku-engine/` の通常ファイルの合計を比べると、759.4 MB から 562.5 MB に減った（1 MB は 100 万バイト）。Mac の `.app` の容量と `desktop-build check` は Mac で別に確かめる（#242）

- 要るもの：Rust（rustup）、Node 22、uv、Xcode のコマンドラインツール
- できた `Tansaku.app` を `/Applications` に入れる。今の常駐サーバーからの移り方は [運用の手順](../../operations/runbook.md)
- 署名は今はその場の署名（ad-hoc）。ほかの人に配る前に Developer ID と公証にする（Issue #229）


## Codex の配布検査

`desktop-build check` は空のデータ領域を HOME と PATH にして Engine を起動し、同梱 SDK と CLI で未認証・ログイン可能の応答が返ること、実行権限、Apache 2.0 ライセンスを確認する。配布物の検査では auth.json と .codex も拒否する。[操作手順](../../operations/ai-provider.md)

Issue #295 の Linux x86_64 での実測。main（e481e92）と統合後のブランチを Python 3.13.5、PyInstaller 6.22.3、署名なしの onedir でビルドし、通常ファイルのサイズを合計した。562,521,531 バイトから 1,015,586,878 バイトに増えた。macOS の .app や圧縮配布時のサイズは異なる。

| 増加分 | MiB |
|---|---:|
| codex | 294.26 |
| codex-exec-server | 75.28 |
| codex-code-mode-host | 56.20 |
| rg | 4.98 |
| bwrap | 0.47 |
| SDK・メタデータ・Engine・Web・ライセンスなど | 0.89 |
| 合計（453,065,347 バイト） | 432.08 |

通常ファイルを SHA-256 で照合した。同一の実行バイナリは重複していない。CLI 付属の補助ファイルは固定バージョンの構成を維持するため同梱する。モデルからの利用可否は [ADR 0071](../../adr/0071-codex-provider.md) の設定で制限する。

## macOS 版の展開容量を比べる（#325）

同じ Mac で、比較する SHA ごとにクリーンなチェックアウトを用意する。ルートで次を実行し、出力とビルドログを残す。Apple Silicon では Rosetta を使わず、`uname -m`、Python、Rust の host（arm64 は aarch64）、完成品の CPU をそろえる。Intel では `--arch x86_64` を使う。別のターゲットや出力先を環境変数で指定しない。

```sh
git status --short --branch
git rev-parse HEAD
sw_vers
uname -m
xcrun --show-sdk-version
uv --version
uv sync --locked
uv run python -c 'import platform; print(platform.python_version(), platform.machine())'
uv run --with pyinstaller pyinstaller --version
node --version
npm --version
rustc -Vv
cargo tauri --version
uv run --project tools/desktop_build desktop-build build
shasum -a 256 uv.lock clients/web/package-lock.json clients/desktop/src-tauri/Cargo.lock
uv run --project tools/desktop_build desktop-build measure --arch arm64
```

[ビルド手順](../../../tools/desktop_build/src/desktop_build/plan.py) は npm ci と Web ビルド、PyInstaller の clean・onedir、Engine の起動検査、`cargo tauri build --bundles app`、秘密の検査の順。[Tauri 設定](../../../clients/desktop/src-tauri/tauri.conf.json) は macOS 13 以上、ad-hoc 署名、起動画面は loading、engine/ は Resources/engine/ に入る。release の完成品を比べる。PyInstaller は `--with` で都度解決され、src-tauri の Cargo.lock は追跡されていない。比較時はログの PyInstaller・フックの版も照合し、同じ版と生成済み Cargo.lock を使う。依存やツールが異なる結果は別条件として記録する。

既存の成果物は末尾にパスを指定して読み取れる。次は既定パスでの照合例。

```sh
app=clients/desktop/src-tauri/target/release/bundle/macos/Tansaku.app
uv run --project tools/desktop_build desktop-build measure --arch arm64 "$app"
find "$app" -type f -size +8388608c -exec file {} +
find "$app" -type l -ls
for bin in "$app"/Contents/MacOS/* "$app"/Contents/Resources/engine/tansaku-engine "$app"/Contents/Resources/engine/_internal/{claude_agent_sdk/_bundled/claude,codex_cli_bin/bin/codex}
do
  lipo -archs "$bin"
done
```

- 展開合計は通常ファイルの論理バイト数を合算し、1 MiB = 1,048,576 bytes で換算する。各行を独立に丸める。ディスク割当量や拡張属性は含めない。配布用 ZIP・DMG があれば別欄に形式・圧縮条件と `stat -f %z 配布ファイル` のバイト数を記録する。app ビルドだけでは作られない。
- シンボリックリンクはたどらず、同じデバイス・inode のハードリンクは相対パスの構成要素順で先頭の一件に計上する。リンク先、大きい順の上位 20 件、空でない同一内容（SHA-256）の別ファイルを表示する。独立したコピーは各々合計に含める。
- Engine の `_internal/` 以下で Claude は `claude_agent_sdk`、Codex は `codex_cli_bin`・`openai_codex`・`licenses/codex` と各 SDK・CLI の dist-info、Web は `tansaku/entrypoints/server/web`。残る Engine 配下（実行ファイルに埋め込まれたコードも含む）が「Engine・依存」、外が「その他」。内数は再加算しない。
- `--arch` は検査用。全通常ファイルの Mach-O ヘッダーを読み、Universal を含め指定 CPU 以外があれば「対象外」に出す。容量からは引かない。完全なバイナリ検証は行わないので該当パスを `file` と `lipo -archs` で確認する。重複候補は `shasum -a 256`、共有ライブラリの参照は `otool -L` でも照合する。

### 12/17 ビルドの参考値（実 Mac、arm64）

司令塔が既存の .app を読み取り計測した値。基準 SHA と当時のツール版は未特定で、今回の measure による再測定は未実施。通常ファイルをデバイス・inode で重複排除し、シンボリックリンクを除外した。

| 当時の分類 | bytes | MiB |
|---|---:|---:|
| codex_cli_bin | 422,500,708 | 402.93 |
| claude_agent_sdk | 320,121,372 | 305.29 |
| Engine 内 server/web | 6,117,791 | 5.83 |
| その他 Engine | 197,881,246 | 188.71 |
| 残り | 12,720,621 | 12.13 |
| 展開合計 | 959,341,738 | 914.90 |
| 内数・Engine 内の pyarrow / libarrow / libparquet 名前合計 | 86,701,660 | 82.69 |

当時の分類はディレクトリ単位。measure では SDK・メタデータ・ライセンスの帰属が異なるので、比較には両ディレクトリの内数も見る。Arrow の内数は Engine 内の相対パスに上記の名前のいずれかを含むファイルを大文字小文字を区別せず一度ずつ数える。依存関係を確定する値ではない。

当時 `file` で確認した 8 MiB 超の実行形式はすべて arm64。小さいファイルや同一内容の別コピーは再測定時の確認対象。両 CLI と付属品は維持する。Arrow は[地図の一括保存](../../../src/tansaku/adapters/store/duckdb_store.py)の `pa.table` に必要で、専用フックで収集範囲を絞っている。名前だけで除外できない。開発用の mypy・pytest・_pytest は既に除外済み。追加で調べるのは独立コピー、対象外 CPU、未使用のデータや共有ライブラリ。参照経路と保存・再起動後の読み直し、両 CLI の動作を確かめるまでは削除可能と判断しない。

### macOS 版で PyArrow の S3 拡張を外す（#326）

変更前の実 Mac で `_s3fs` と `libarrow_s3` は合わせて約 7.8 MiB。司令塔が `otool -L` で確認したところ、`libarrow_s3` の直接参照元は `_s3fs` だけだった。

- 製品で PyArrow を直接使うのは [DuckDB への一括保存](../../../src/tansaku/adapters/store/duckdb_store.py)の `pa.table`。S3 のファイルシステムは使わない。固定版 26.0.1 の `pyarrow.fs` は `pyarrow._s3fs` の ImportError を処理し、S3 が無くても読み込める。
- [ビルド手順](../../../tools/desktop_build/src/desktop_build/plan.py)で macOS の PyInstaller にだけ `--exclude-module pyarrow._s3fs` を渡す。`pyarrow.lib` 本体が直接参照する多数の dylib は必要なので、共有ライブラリは従来どおり依存解析に任せる。別の参照元があれば `libarrow_s3` も残す。署名後の削除は行わない。
- Cloud では Linux x86_64（Python 3.13.5、PyInstaller 6.22.3、contrib hooks 2026.11）で、ビルド引数を組むときだけ macOS の分岐を選んで onedir を作った。解析ログで `pyarrow.fs` からの参照が optional と出て、成果物に上記 2 点が無く、両 CLI に実行権限があり、既存の Engine 検査も通った。空のデータ領域で同梱 Engine に `POST /api/maps` で `tests/fixtures/sample_repo` を登録し、DuckDB への保存後にプロセスを終了。同じ領域で起動し直し、再登録せず `GET /api/maps/{id}` で集計の一致、`/entries` で入口 4 件、`/flow?entry=sample_app.main.create_order` で `sample_app.db.get_db` への呼び出しを確認した。

#### 実 Mac での比較結果

[ADR 0079](../../adr/0079-macos-bundle-size.md) に沿って、司令塔が同じ一時領域の下で変更前後を別々にビルドした。条件は macOS 26.3 arm64、Python 3.14.3、PyInstaller 6.22.3、contrib hooks 2026.11、Tauri release、ad-hoc 署名。完成した .app の展開容量は **8,219,666 bytes（7.84 MiB、約 0.86%）減った**。

| 計測項目 | 変更前 `2174d9c0` | 変更後 `be485165` |
|---|---:|---:|
| 通常ファイル数 | 439 | 437 |
| 展開合計（bytes） | 950,681,761 | 942,462,095 |
| 展開合計（MiB） | 906.64 | 898.80 |
| Engine・依存（MiB） | 179.84 | 172.00 |
| うち Arrow の名前一致分（MiB） | 82.80 | 74.96 |
| Claude（MiB） | 305.29 | 305.29 |
| Codex（MiB） | 403.56 | 403.56 |
| Web（MiB） | 5.84 | 5.84 |
| その他（MiB） | 12.11 | 12.11 |

変更後の .app に `_s3fs` と `libarrow_s3` は無かった。初回の `desktop-build build` では Codex の未認証状態の検査だけが失敗した。原因は不明。同じ Engine で `desktop-build check` を再実行すると通り、続けて `cargo tauri build --bundles app` と `desktop-build scan` が成功した。

完成品で `codesign --verify --deep --strict` と同梱の両 CLI の `--version` が通った。地図を保存し、別プロセスで入口 4 件を読み戻せた。隔離したデータ領域で同梱 Engine が画面を配信し、送信先を Codex から Claude に切り替えられることも確認した。実ユーザーの設定とインストール済みアプリには触れていない。

#### 比較を再現する手順

上記の計測手順で変更前後の条件をそろえる。基準の `2174d9c0` には `measure` がないため、両方の .app を計測するときは `measure` を備えた同じチェックアウトから各成果物の絶対パスを指定する。次は arm64 の例。最後のコマンドは各参照元のファイル名と S3 ライブラリへの依存を表示する。

```sh
uv run --project tools/desktop_build desktop-build build
app="$PWD/clients/desktop/src-tauri/target/release/bundle/macos/Tansaku.app"
# ここからは measure のあるチェックアウトで実行する
uv run --project tools/desktop_build desktop-build measure --arch arm64 "$app"
engine="$app/Contents/Resources/engine"
find "$engine" \( -name '_s3fs*' -o -name 'libarrow_s3*' \) -print
find "$engine" -type f \( -name '*.so' -o -name '*.dylib' -o -name tansaku-engine \) -exec otool -L {} + |
  awk '/:$/ {src=$0; next} /libarrow_s3/ {print src, $0}'
```

展開合計と「Engine・依存」の差、両 CLI の内数を記録する。変更後の .app でも上記の保存・再起動・読み戻しを試す。PyArrow 更新時や S3 を使い始めるときは、任意 import と参照元を再確認し、必要になったら除外を撤回する。

保存と別プロセスでの読み出しを手早く確かめるには、同じ一時領域で次を実行する。地図の入口数が 4 で、一覧に FastAPI の 3 件とスクリプトの 1 件が出ることを確認する。

```sh
data=$(mktemp -d)
"$engine/tansaku-engine" map tests/fixtures/sample_repo --data-dir "$data" --json
test -s "$data/maps.duckdb"
"$engine/tansaku-engine" entries tests/fixtures/sample_repo --data-dir "$data" --json
```
