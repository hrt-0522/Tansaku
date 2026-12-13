---
title: 詳細設計：コードを読めるようになる練習
kicker: TANSAKU · 読む練習
lead: 地図を見せるだけでは、人はコードを読めるようにならない。プログラム理解の研究に沿って、段ごとに「自分で予想して書く → 地図で確かめる」をくり返す練習の形を決める。
numbered: true
meta:
  - [型, 詳細設計（案内役・出題役）]
  - [関係する文書, '[要件定義書 7.15](../product/requirements.md#715-読む練習のガイド案内役出題役)・[ADR 0041](../adr/0041-predict-then-check.md)・[ロードマップ](roadmap.md)・[画面](ui.md)']
---

## 1. ねらい

今の画面は、地図の数字と一覧を並べている。本人の言葉では「何を見たらいいか分からない。これではコードリーディングできるようにならない」。

研究が示すのは次のことだ。

- 読める人は、ただ眺めていない。見当（仮説）を立て、コードで確かめ、外れたら直している
- 読める人は、どこから読むかと、何を読まないかを決めている
- 学ぶ人は、自分で説明したり予想したりしたときに一番伸びる。答えを先に見せると、分かった気になるだけになりやすい

そこで Tansaku は、地図を「答え合わせの相手」として使う。段ごとに、やることと見るところを示し、問いに自分で答えてもらい、答えたあとで地図の事実と見比べる。

## 2. 研究から分かったこと

番号は 11 節の出典。論文は本文か要旨で中身を確かめたものだけを書いた。

### 2.1 人はどう分かっていくか

| 知見 | 中身 | 設計への効き目 |
|---|---|---|
| 上から見当を付ける（Brooks [1]） | 全体についての仮説を先に立て、細かい仮説に分けながら、コードの中の目印で確かめていく | 段 1 は「構造から作りを推測する」。推測を書いてから地図を見る |
| 流れから組み立てる（Pennington [2]） | 慣れたプログラマも、最初は制御の流れ（何がどの順で動くか）で覚える。目的とデータの流れは、読み進めてから分かる | 段 4 は流れを先に、段 5 で入出力と目的。目的の問いは流れの問いの後に置く |
| 都合で読み方を変える（Letovsky [3]、von Mayrhauser と Vans [4]） | 人は上からと下からを、手がかりに応じて行き来する。読みながら問いと推測を立て続ける | 段の順は勧めるだけにし、どの段にも戻れる・飛べるようにする |
| 道具の決まり（Storey [5]） | 道具は、読み方を切り替えやすくし、覚えておく負担を減らすべきだ | 今いる段・たどった道・メモを、いつも横に出す |

### 2.2 読める人と、まだの人の違い

| 知見 | 中身 | 設計への効き目 |
|---|---|---|
| 目印（ビーコン。Wiedenbeck [6]） | 慣れた人は、目印になる行（入れ替えの処理など）を見て働きを当て、よく覚えている。置き場所の違う目印は、間違った理解を生む | 本文の前に、名前とシグネチャで働きを当てさせる。当てたあとで本文を見る |
| 読む順（Busjahn ほか [7]） | 熟練者ほど、コードを上から 1 行ずつ読まない。実行の順や、目的に沿って飛ぶ | 「ファイルを上から読む」ではなく、流れの順に関数を見せる |
| 実務の読み方（Roehm ほか [8]） | 28 人の観察。始める場所を経験で決め、関係ない所を読まない。仮説を立てて試す。メモを取る。専用の理解の道具はほとんど使わない | 始める場所（代表の入口）をプログラムが選ぶ。仮説を書く欄とメモを置く。今の IDE の動き（定義へ飛ぶ）に近い操作にする |
| 新しく入った人（Dagenais ほか [9]） | 18 のプロジェクトの新人。早く小さく試すこと・構造と文化を自分のものにすること・進み具合を確かめられることが、慣れ方を左右した | 段ごとの進み具合を出す。対象のコードは動かさない決まりなので、「試す」の代わりにテストと見本を読む段を置く |

### 2.3 人は何を問うか

| 知見 | 中身 | 設計への効き目 |
|---|---|---|
| 44 の問い（Sillito ほか [10]） | 変更の作業で人が立てる問いは 4 つに分けられる。起点を見つける → 起点から広げる → まとまり（いくつかの点とつながり）を分かる → まとまり同士を比べる。道具はとくに後ろの 2 つを助けていない | 段の問いをこの 4 つの順に並べる。後ろ 2 つ（流れ全体・違い）を画面で一番助ける |
| たどり着けるかの問い（LaToza と Myers [11]） | 「ここからあそこへ届くか」「この値はどこから来るか」は、1 日に 9 回以上立ち、難しく、長い作業の多くを占める | 「この入口からこの関数へ届くか」「どの入口から届くか」の答えを地図から出す |

### 2.4 道具が負担になっている

| 知見 | 中身 | 設計への効き目 |
|---|---|---|
| 探す・結ぶ・集める（Ko ほか [12]） | 作業は「関係する所を探す → つながりをたどる → 集めておく」のくり返し。時間の 35% が画面の行き来に消え、集めたものをタブやスクロールの位置で覚えては、なくしていた | たどった道と集めた点を、画面が覚えて横に出す。点を押すとソースと図が同時に動く |
| 時間の 58%（Xia ほか [13]） | 78 人の 3,148 時間の記録で、開発の時間の約 58% は理解に使われていた | 理解は付け足しの作業ではない。速く確かめられることが、そのまま時間を減らす |

### 2.5 どうすれば身につくか

| 知見 | 中身 | 設計への効き目 |
|---|---|---|
| 自分で説明する（Chi ほか [14]、Java での確かめ [15]） | 例を読みながら自分に説明する人ほど伸びる。プログラミングでも、説明した量と伸びが結びつく | 各段に、一言で書く問いを置く |
| 予想してから動かす（PRIMM [16]） | 予想 → 実行 → 調べる → 直す → 作る、の順で授業を組む | 「予想を書く → 地図で確かめる」を、すべての問いの形にする |
| 技を分けて教える（Xie ほか [17]） | 「たどる」「型を分かる」などの技を分けて順に教えると、負担が減り、誤りが減った | たどる問い（流れ・届くか）を先に、目的と責務の問いを後に |
| 読む力の格子（Block Model。Schulte [18]） | 理解を「細かさ（字句・まとまり・関係・全体）」と「見方（文面・実行・目的）」の格子で見る。目的と全体の問いが抜けやすい | 問いが格子のどこにあたるかを持ち、段の問いが文面だけに偏らないようにする |
| 一度に持てる量（Cowan [19]） | 人が同時に持てるのは 4 まとまりほど | 一度に強く出すものを 4 つまでにする。残りは「ほか N 件」 |
| 慣れたら支えを減らす（Kalyuga [20]） | 初心者を助ける支えは、慣れた人には邪魔になり、かえって負担を増やす | ヒントは段の初めだけ自動で出し、慣れたら押したときだけ出す。予想の欄は飛ばせる |
| 変数の役（Sajaniemi [21]） | 変数は、数え役・集め役・最新の値の入れ物など、少ない役に分けられる。役を教えると読む力が上がった | 段 3（変数）を作るときに、役で見せる（後の段） |

### 2.6 AI と学ぶこと

| 知見 | 中身 | 設計への効き目 |
|---|---|---|
| IDE の中の LLM（Nam ほか [22]） | 32 人で、LLM の助けはウェブ検索より作業を終わらせやすくした。学生と仕事の人で、使い方と効き目が違った | チャットは残す。ただし練習の答えを先に言わせない |
| 広がる差（Prather ほか [23]） | 生成 AI は、もともと進め方が分かっている人を速くし、分かっていない人のつまずきを増やした。後者は「できている」と思い込んだ | LLM は人が答えたあとにだけ講評する。講評は地図の事実を根拠に付け、印を付ける |

## 3. 練習の決まり

2 節から、次の 7 つを決める。どれもプログラムで守れる。

1. **予想が先、地図が後**：問いの答え（地図の事実）は、人が書くか「答えを見る」を押すまで伏せる
2. **起点から広げる**：問いは「起点を見つける → 広げる → まとまりを分かる → 比べる」の順に並べる
3. **流れが先、目的が後**：たどる問いを先に、責務と目的の問いを後に
4. **名前で当ててから本文**：関数は名前・シグネチャ・呼ばれ方を先に出し、働きを当ててから本文を開く
5. **一度に 4 つ**：強く出す点は 4 つまで。残りは数で出し、黙って落とさない
6. **道とメモを画面が持つ**：たどった点・書いた答え・メモを、いつも横に出す
7. **支えは減らす**：ヒントは段の初めだけ自動で出す。予想の欄は飛ばせる

## 4. 読む手順

本人が挙げた手順に、研究の「確かめる」と「比べる」を足した 7 段にする。[ロードマップ](roadmap.md) の段は「何を読むか」を選び、この手順は「それをどう読むか」を決める。

| 段 | やること | 見るところ（Tansaku が出す） | 自分で答える問い（例） | 地図の答え（プログラム） |
|---|---|---|---|---|
| 1. 構造から作りを推測する | フォルダとファイルの名前だけで、どんな層やまとまりがあり、どちらがどちらを使うかを推測する | 上のフォルダ（ロードマップの「全体の形」、7 件まで）、名前、関数の数。依存の矢印はまだ見せない | このリポジトリはどんな層に分かれていると思うか。どのまとまりが、どのまとまりを使うと思うか | 推測した層と向きを、実際のモジュールの依存と比べる（6.2）。合う・食い違う・推測に無いつながり |
| 2. 責務を言葉にする | 中核のまとまりごとに、何を受け持つかを一言で書く | 中核のモジュール（5 件まで）。中の関数の名前、呼ぶ先と呼ばれ元のまとまり | このモジュールは何を受け持つか（一言）。どのまとまりから使われると思うか | 呼ばれ元・呼ぶ先のまとまりと数、入口から届くか、層（決まりで分けたもの） |
| 3. 機能を 1 つ選ぶ | 機能か入口を 1 つ選び、何が起きるかを予想する | 機能一覧と代表の入口（5 件まで）。小さい流れから | この入口に何を渡すと、何が返ると思うか | 入口の受け取るもの（本文の形・依存の注入）、届く関数の数 |
| 4. 入口から流れを追う | 流れの順に関数を見て、次に何が呼ばれるかを当てながら進む | 段 1 の流れ。今の関数の名前とシグネチャ、そのあとに本文。外の呼び出しとユーティリティは畳んで数 | 次に呼ばれる関数はどれか。この関数からあの関数へ届くか。流れを呼ばれる順に並べる | 流れのつながり。届くか（道つき）。呼ばれる順 |
| 5. 入出力と依存を確かめる | 流れの要の関数で、受け取るもの・返すもの・頼るものを確かめ、目的を書く | 入出力と依存の見方。頼る中のモジュール（層つき）と外のライブラリ | この関数は何を受け取り何を返すか。何に頼るか。何のためにあるか（一言） | 受け取るもの、頼るもの（返すもの・例外は #81 の後） |
| 6. テストと見本で確かめる | 自分の理解を、テストと見本の使い方と照らす | 代表の入口に届くテストと見本（ロードマップの「確かめる」） | このテストは流れのどこを確かめているか。自分の予想と違ったところは | テストから届く関数と、入口の流れとの重なり |
| 7. ほかと比べる（後の段） | 似たリポジトリの、似た機能の流れと比べる | 比較の見方（[要件 7.12](../product/requirements.md#712-似たリポジトリとの比較)） | 2 つの作りの違いは何か。それぞれ何を得て何を払っているか | 層・流れ・入口の違いの数（判断はしない） |

- 段 1〜6 は MVP、段 7 は比較（7.12）と一緒に作る
- 段ごとに「この段でやること」「見るところ」「次の段」を一行ずつ画面の上に出す
- 段は戻れる。飛ばした段は「飛ばした」と出す（責めない）

## 5. 一つの問いの進み方

```text
問いを出す ─→ 予想を書く（飛ばしてもよい）─→ 地図の答えを開く ─→ 見比べて一言ふり返る ─→ 次の問い
               │                                │
               └ ヒント（見るところを光らせる）       └ 根拠のファイルと行・流れの中の場所
```

- 選ぶ・並べる・届くかの問いは、プログラムが採点する（正解は地図が持つ。[7.11](../product/requirements.md#711-問題モード出題役) と同じ）
- 一言で書く問い（責務・目的・違い）は、採点しない。地図の事実を並べて、人が自分で照らす。望めば LLM が講評する（7 節）
- 書いた答えとふり返りは、地図とコミットに結び付けて手元に残す（残す場所は U-11）

## 6. 画面での支え方

画面の作りは [画面](ui.md) が正本。ここでは練習のために要ることだけを書く。

### 6.1 並べ方

- 真ん中を 2 つに分け、左に練習（段・問い・答え）、右にソースか図を出す。図と本文を別の画面に分けない（分けると目で探す手間が増える）
- 点を押すと、ソースのその行と、図のその点が同時に光る
- 強く出す点は 4 つまで。残りは「ほか N 件」
- 横の欄に、たどった道（押した点の並び）と、書いた答え・メモを出す

### 6.2 構造からの推測を、地図と比べる

段 1 は reflexion model（Murphy ほか [24]）の形にする。

1. 人が、上のフォルダを層かまとまりに分け、使う向きの矢印を引く（選ぶだけでよい）
2. プログラムが、モジュール同士の依存（calls・depends・references）を、人が分けたまとまりに寄せて数える
3. 次の 3 つを出す
   - 合う：推測の矢印があり、実際の依存もある
   - 食い違う：推測に無い向きの依存が、実際にある（数と例の場所）
   - 無い：推測の矢印があるのに、実際の依存が無い
4. 食い違いの例を押すと、そのつながりのソースへ飛ぶ

推測、寄せ方、比べ方はどれも決まった手順で、LLM は使わない。

### 6.3 支えを減らす

- 段の初めの問いだけ、ヒント（見るところを光らせる）を自動で出す。2 つめからは押したときだけ
- 「予想を飛ばす」をいつも置く。慣れた人が答えだけ見たいときに邪魔をしない

### 6.4 進み具合

- 段ごとに、答えた問いの数を出す
- 流れの段では、見た関数の数と、その入口から届く関数の数を並べる（例：「届く 42 のうち 12 を見た」）

## 7. プログラムと LLM の分担

| すること | するのは |
|---|---|
| 段の並び、段ごとに出す項目と上限 | プログラム（ロードマップと同じ地図の数） |
| 問いの選び方と並び、問いの正解、外れの選択肢 | プログラム（地図の事実だけから。LLM が足したつながりは使わない） |
| 選ぶ・並べる・届くかの採点 | プログラム |
| 構造からの推測と実際の依存の比べ（6.2） | プログラム |
| 進み具合、たどった道、メモを残すこと | プログラム |
| 問いの文の言い換え | LLM（正解と選択肢が変わっていないことをプログラムが確かめる。印を付ける） |
| 一言で書いた答え（責務・目的・違い）への講評 | LLM（人が書いたあとだけ。根拠に地図の点を付け、地図に無い点を挙げたら使わない。印を付ける） |

- LLM の認証が無くても、講評のほかは全部動く
- 講評は「どちらが良いか」の判断をしない（[要件 7.12](../product/requirements.md#712-似たリポジトリとの比較) と同じ）

## 8. 問いの型

Sillito ほか [10] の 4 つの分け方に、地図で答えが出るものを当てた。「格子」は Block Model [18] のどこにあたるか。

| 分け方 | 問いの型 | 答えの形 | 地図の答え | 格子 | 段 |
|---|---|---|---|---|---|
| 起点を見つける | この機能は、どの入口から始まるか | 選ぶ | 機能の入口 | 関係・目的 | 3 |
| 起点を見つける | この名前の関数は、どのまとまりにあるか | 選ぶ | 点のモジュール | 字句・文面 | 1・2 |
| 広げる | この関数を呼ぶのはどれか / この関数が呼ぶのはどれか | 選ぶ（複数） | calls のつながり | 関係・実行 | 4 |
| 広げる | このモジュールは、どのまとまりに頼るか | 選ぶ（複数） | モジュールの依存 | 関係・文面 | 2・5 |
| まとまりを分かる | 流れの関数を、呼ばれる順に並べる | 並べる | 流れの順 | まとまり・実行 | 4 |
| まとまりを分かる | この入口からこの関数へ届くか | はい・いいえ | 届くか（道つき） | 全体・実行 | 4 |
| まとまりを分かる | この入口は何を受け取るか | 選ぶ | 入口の受け取るもの | まとまり・文面 | 3・5 |
| まとまりを分かる | このモジュールの責務は何か / この関数は何のためにあるか | 一言 | 採点しない。呼ばれ元・呼ぶ先・層・入口を並べる | 全体・目的 | 2・5 |
| まとまりを分かる | この関数を変えると、どの入口に響くか | 選ぶ（複数） | 逆向きにたどって届く入口 | 全体・実行 | 5 |
| 比べる | このテストは流れのどこを確かめているか | 選ぶ（複数） | テストから届く関数と流れの重なり | 関係・目的 | 6 |
| 比べる | 推測した層と、実際の依存の違いは | 図に描く | 6.2 の比べ | 全体・目的 | 1 |
| 比べる | 2 つのリポジトリの、この機能の流れの違いは | 一言 | 違いの数（7.12） | 全体・目的 | 7 |

- 結べない呼び出しが関わる問いは、正解にしない。「地図で結べていない呼び出しがある」と答えと一緒に出す
- 返すもの・例外の問いは、地図に足してから（#81）

## 9. 守ること

- 対象のコードは動かさない。研究では「動かして確かめる」が大事だが（[8]・[9]）、Tansaku はテストと見本を読む段（段 6）で代える
- 地図に無いことを答えに足さない。LLM の講評にも印を付ける
- 練習の答え（地図の事実）は、ソースの本文を送らずに作れる。LLM の講評に本文を送るかは U-03 に従う

## 10. まだ無いもの

- 練習の画面と、問いを作る API：Web 画面の作り直し（ガイドの画面）と一緒に作る
- 6.2 の比べ：人が分けたまとまりと矢印を受け取り、合う・食い違う・無いを返す API
- 答えとメモを残す場所（U-11）
- 段 3（変数）の役での見せ方 [21]
- 練習の効き目を確かめること：本人が知らないリポジトリで、段ごとの問いに答えられるまでの時間と正しさを、練習ありと無しで比べる（[評価の設計](evaluation.md) に足す）

## 11. 出典

1. R. Brooks, "Towards a theory of the comprehension of computer programs," *Int. J. Man-Machine Studies* 18(6), 1983.（要約：[Mental Models and Program Understanding](https://www.cs.kent.edu/~jmaletic/cs69995-PC/papers/MentalModels-ProgUnder.pdf)）
2. N. Pennington, "Stimulus structures and mental representations in expert comprehension of computer programs," *Cognitive Psychology* 19, 1987. [doi:10.1016/0010-0285(87)90007-7](https://doi.org/10.1016/0010-0285(87)90007-7)
3. S. Letovsky, "Cognitive processes in program comprehension," *J. Systems and Software* 7(4), 1987. [doi:10.1016/0164-1212(87)90032-X](https://doi.org/10.1016/0164-1212(87)90032-X)
4. A. von Mayrhauser, A. M. Vans, "Program understanding behavior during debugging of large scale software," ESP 1997. [PDF](https://www.cs.kent.edu/~jmaletic/cs69995-PC/papers/von_mayrhauser97.pdf)
5. M.-A. Storey, F. D. Fracchia, H. A. Müller, "Cognitive design elements to support the construction of a mental model during software exploration," *J. Systems and Software* 44(3), 1999. [dblp](https://dblp.org/rec/journals/jss/StoreyFM99)
6. S. Wiedenbeck, "Beacons in computer program comprehension," *Int. J. Man-Machine Studies* 25, 1986. [doi:10.1016/S0020-7373(86)80083-9](https://doi.org/10.1016/S0020-7373(86)80083-9)
7. T. Busjahn ほか, "Eye Movements in Code Reading: Relaxing the Linear Order," ICPC 2015. [doi:10.1109/ICPC.2015.36](https://doi.org/10.1109/ICPC.2015.36)
8. T. Roehm, R. Tiarks, R. Koschke, W. Maalej, "How do professional developers comprehend software?," ICSE 2012. [PDF](https://memphis-cs.github.io/comp-7085-8085-2012-fall/papers/Roehm2012ICSE.pdf)
9. B. Dagenais ほか, "Moving into a New Software Project Landscape," ICSE 2010. [PDF](https://www.cs.mcgill.ca/~martin/papers/icse2010.pdf)
10. J. Sillito, G. C. Murphy, K. De Volder, "Questions Programmers Ask During Software Evolution Tasks," FSE 2006. [PDF](https://www.cs.ubc.ca/~murphy/papers/other/asking-answering-fse06.pdf)
11. T. D. LaToza, B. A. Myers, "Developers Ask Reachability Questions," ICSE 2010. [PDF](https://memphis-cs.github.io/comp-7085-8085-2012-fall/papers/LaToza2010ICSE.pdf)
12. A. J. Ko, B. A. Myers, M. J. Coblenz, H. H. Aung, "An Exploratory Study of How Developers Seek, Relate, and Collect Relevant Information during Software Maintenance Tasks," *IEEE TSE* 32(12), 2006. [doi:10.1109/TSE.2006.116](https://doi.org/10.1109/TSE.2006.116)
13. X. Xia ほか, "Measuring Program Comprehension: A Large-Scale Field Study with Professionals," *IEEE TSE* 44(10), 2018. [PDF](https://xin-xia.github.io/publication/TSE17.pdf)
14. M. T. H. Chi ほか, "Eliciting self-explanations improves understanding," *Cognitive Science* 18, 1994. [PDF](https://pcl.sitehost.iu.edu/rgoldsto/courses/cogscilearning/chiselfexplanation.pdf)
15. プログラミングの例での自己説明の確かめ（NSF PAR）. [par.nsf.gov/biblio/10188359](https://par.nsf.gov/biblio/10188359)
16. S. Sentance, J. Waite, M. Kallia, "Teaching computer programming with PRIMM: a sociocultural perspective," *Computer Science Education* 29, 2019.（解説：[Raspberry Pi Foundation](https://www.futurelearn.com/info/?p=454283)）
17. B. Xie, D. Loksa ほか, "A theory of instruction for introductory programming skills," *Computer Science Education* 29, 2019. [PDF](https://faculty.washington.edu/ajko/papers/Xie2019IntroCSTheoryOfInstruction.pdf)
18. C. Schulte, "Block Model: an educational model of program comprehension as a tool for a scholarly approach to teaching," ICER 2008.（解説：[Raspberry Pi Foundation の要約](https://static.raspberrypi.org/files/curriculum/quickreads/12-Pedagogy_Summary_Block_Model_V3_2023.pdf)）
19. N. Cowan, "The magical number 4 in short-term memory," *Behavioral and Brain Sciences* 24(1), 2001. [PubMed](https://pubmed.ncbi.nlm.nih.gov/11515286/)
20. S. Kalyuga, "Expertise Reversal Effect and Its Implications for Learner-Tailored Instruction," *Educational Psychology Review* 19, 2007. [PDF](https://www.uky.edu/~gmswan3/EDC608/Kalyuga2007_Article_ExpertiseReversalEffectAndItsI.pdf)
21. J. Sajaniemi, "Roles of variables"（要約：[Roles of Variables Summary](https://www.cs.mtsu.edu/~untch/1170/public/RolesSummary.html)）
22. D. Nam ほか, "Using an LLM to Help With Code Understanding," ICSE 2024. [arXiv:2307.08177](https://arxiv.org/abs/2307.08177)
23. J. Prather ほか, "The Widening Gap: The Benefits and Harms of Generative AI for Novice Programmers," ICER 2024. [arXiv:2405.17739](https://arxiv.org/abs/2405.17739)
24. G. C. Murphy, D. Notkin, K. Sullivan, "Software Reflexion Models: Bridging the Gap Between Source and High-Level Models," FSE 1995. [ページ](https://www.cs.ubc.ca/~murphy/papers/rm/fse95.html)

実務家の本と集まり（考え方の参考。上の設計の根拠には使っていない）：

- F. Hermans, *The Programmer's Brain*, Manning, 2021（著者による Code Reading Club：[CodeReadingClubs/Resources](https://github.com/CodeReadingClubs/Resources)。「最初のひと目」「部品と関係を見つける」「大事な行」「要約」の練習）
- D. Spinellis, *Code Reading: The Open Source Perspective*, Addison-Wesley, 2003（[著者のページ](https://www.spinellis.gr/codereading/)）
