---
title: 詳細設計：読み方のロードマップ
kicker: TANSAKU · ロードマップ
lead: リポジトリを入れると、何から・どの順で・どの粒度で読むかの道筋を、地図の数字からプログラムが選んで出す。
numbered: true
meta:
  - [型, 詳細設計（案内役）]
  - [関係する文書, '[要件定義書 7.13](../product/requirements.md#713-読み方のロードマップ案内役)・[ADR 0031](../adr/0031-reading-roadmap-from-map.md)・[CLI](clients/cli.md)']
  - [コード, '`src/tansaku/application/usecases/roadmap.py`']
---

## 1. 人がコードを分かっていく順と、段の対応

コードを読むときの人の分かり方の研究から、段の並びを決めた。

| 知見 | 中身 | 段 |
|---|---|---|
| 上から読む（Brooks） | 全体の見当を先に立て、細かくしながらコードに当てはめる | 1. 全体の形 |
| 流れから組み立てる（Pennington） | まず処理の流れ（呼ばれる順）をつかみ、それをまとめて意味にする | 2. 代表の入口 |
| まとまり（チャンキング） | 一度に持てる量は少ない。小さいまとまりにすると多く持てる | どの段も上限で絞る。入口は小さい流れから |
| 目印（ビーコン、Soloway と Ehrlich・Wiedenbeck） | よく知った名前や形を見ると、中を読まずに働きが分かる | 4. 共通の部品は名前で読む |
| 両方を行き来する | 人はどちらかだけでなく、慣れに合わせて行き来する | 3. 中核（流れを読んだあとに、まとまりで読む） |
| 自分で予想して確かめる | 答え合わせがあると覚える | 5. テストと見本で確かめる。後の段で問題モード（7.11）へ |

参考：
- [Mental Models and Program Understanding（Brooks・Soloway・Pennington の比較）](https://www.cs.kent.edu/~jmaletic/cs69995-PC/papers/MentalModels-ProgUnder.pdf)
- [Measuring Neural Efficiency of Program Comprehension（ビーコンとチャンキングの fMRI での確かめ）](https://www.se.cs.uni-saarland.de/publications/docs/SPP+17.pdf)
- [Identifying Key Classes for Initial Software Comprehension（依存のグラフから最初に読むクラスを選ぶ）](https://conf.researchr.org/details/icse-2023/icse-2023-technical-track/29/Identifying-Key-Classes-for-Initial-Software-Comprehension-Can-We-Do-It-Better-)

この表は「何を読むか」を選ぶための根拠。選んだものを「どう読むか」（予想して確かめる問い）と、研究のくわしい出典は [読む練習](reading-practice.md) にある。

## 2. 選び方

どれも地図だけから決まる。並びの同点は id の順で決め、同じ地図ならいつも同じものが出る。

- **使うつながり**：流れと同じ種類（calls・depends・references・decorated_by）で、結び先のあるもの。LLM が足したつながりは使わない
- **テストと見本**：pytest の入口があるモジュールと、名前の一部が `tests`・`test`・`conftest`・`test_…`・`docs`・`docs_src`・`examples`・`example`・`samples`・`demo`・`demos`・`spikes`・`spike` のモジュール。モノレポで名前に出ないフォルダもあるので、ファイルの場所のフォルダ名でも同じ決まりで見る
- **候補の入口**：テストと見本のほかの入口。無ければテストと見本の入口を使う

| 段 | 選ぶもの | 並び | 上限 |
|---|---|---|---|
| 1. 全体の形 | テストと見本でないモジュールの名前から共通の頭を除いた、1 つ下のまとまり | 関数の数の多い順 | 7 |
| 2. 代表の入口 | 候補の入口から、まだ覆っていない届く関数を一番多く持つものを順に選ぶ。自分のほかに新しく覆うものが無くなったら止める | 届く関数の少ない順（小さい流れから） | 5 |
| 3. 中核のモジュール | 候補の入口から届くモジュール（共通の部品とテスト・見本を除く） | 届く入口の数、通る関数の数の多い順 | 5 |
| 4. 共通の部品 | 入口から届き、2 つ以上の関数から呼ばれ、中の関数を呼ばない関数（テスト・見本を除く） | 呼ぶ関数の数、届く入口の数の多い順 | 7 |
| 5. 確かめる | 代表の入口ごとに、そこへ届くテストと見本 | 近い順（つながりの数） | 入口ごとに 1 |

上限で絞った数は、段ごとの `omitted` に残す（画面では「ほか N 件を見る」で開ける）。`all=true` のときは上限を外し、代表の入口の段は選ばなかった入口も「新しく覆う 0」として後ろに並べる。

## 3. 出す形

`roadmap(code_map, limits)` が `Roadmap` を返す。`tansaku roadmap <path> --json` と、サーバーの API は同じ形で出す。

```json
{
  "functions": 1156, "reachable": 360, "covered": 302,
  "steps": [
    {"id": "entries", "order": 2, "title": "…", "why": "なぜこの段を読むか", "how": "どう読むか",
     "items": [{"order": 1, "node_id": "…", "label": "…", "file": "…", "line": 10,
                "metrics": {"reach": 4, "new": 3}, "target": null}],
     "omitted": 66}
  ]
}
```

- `id`：`overview`・`entries`・`core`・`shared`・`check`
- `node_id`：全体の形と中核はモジュール（まとまり）、入口は入口の点（そのまま流れに渡せる）、共通の部品は関数、確かめるはテストか見本の点
- `target`：確かめる段だけ。そのテストが届く代表の入口
- `metrics`：数の根拠。全体の形 `functions`・`modules`、入口 `reach`・`new`、中核 `entries`・`functions`、共通の部品 `callers`・`entries`、確かめる `distance`
- `file`・`line`：地図の点から。まとまりで点が無いときは空と 0

## 4. 大きいリポジトリ

- 地図を 1 回引き直し、候補の入口ごとに 1 回たどる。FastAPI 本体（関数 1,156・入口 71）で、地図を作るのを含めて 1 秒かからない
- 上限があるので、出す量はリポジトリの大きさによらない

## 5. まだ無いもの

- 各段の項目の働きを LLM が一言で添えること（印を付ける）
- 層（7.6）が分かったあとに、層の順で中核を並べること
- 上限を CLI から変えること
