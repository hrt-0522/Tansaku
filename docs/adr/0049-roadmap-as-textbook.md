---
title: ADR 0049：ロードマップを、リポジトリごとの章立ての教科書にする。章と歩みはプログラムが決め、届く関数を全部 1 回は説明する
status: accepted
date: 2026-12-14
---

## 背景

利用者の言葉（2026-12-14）：「このプロダクトを理解した」と言えるのは何か、という目的が見えていない。今の画面は依存・関数名・場所を機械的に見せるだけで、結局自分の力でたどる必要がある。ロードマップをたどれば、そのリポジトリのコードの一挙手一投足が分かる、をゴールにしたい。読み方ガイドはいらない。ロードマップを主役にし、1 ページに詰めず、章ごとにリッチに。アーキテクチャ・機能一覧・入口・流れ・入出力は残すが、自分で調べるための資料で、階層が違う。

研究も同じ向きを指す。初心者は部品（構造）しか見ず、慣れた人は振る舞いと目的で理解している（Hmelo-Silver と Pfeffer 2004）。初心者には、自分で解かせるより、解き方を全部見せた例（解説つきの例題）を先に読ませるほうが早く身につく（Sweller と Cooper 1985）。慣れてきたら、例の説明を少しずつ減らす（Renkl ほか 2002、Kalyuga 2007）。今のガイドは「どう読むか」の手引きだけで、たどる作業を本人に任せていた。

## 決めたこと

### 「理解した」の定義

次の 5 つが言えること。教科書はこの順に章を並べ、章の終わりの確認問題（後の Issue。正解は地図が持ち、プログラムが採点する）で確かめる。

1. 目的：何のためのプロダクトで、主な機能は何か
2. 構造：層と主な部品、それぞれの受け持ち、使う向き
3. 振る舞い：機能ごとに、入口から何が・どの順で呼ばれ、どこで分かれ、何を返すか
4. データ：大事なデータがどこで作られ、使われるか
5. 変更の見当：ここを変えるとどの機能に響くか

### 章と歩みはプログラムが決める

- 章：これは何か → 全体の作り → 大事なデータ → 機能ごとの章 → 付録（共通の部品・地図で追えないところ）
- 機能ごとの章は、入口から呼ばれる順（行の順）に 1 歩ずつ関数を並べる（ウォークスルー）。小さい流れの章から
- 前の章で説明した関数は「第 N 章で説明済み」にし、中を開かない。後の章ほど短くなる
- 共通の部品（多くから呼ばれ、中から別の関数へ届かないもの）は付録で 1 回だけ説明する
- 新しく説明する関数の無い入口は、章を作らず、その機能の「同じ形の入口」に並べる
- DB の移行の入口は、製品の機能の章の後ろに回す

### 抜けを出さない

候補の入口から届く関数は、どれかの機能の章か付録で必ず 1 回は説明される。`explained` と `reachable` の数を出し、外れた関数は `unexplained` に名前で出す（プログラムで確かめる）。地図で結べない呼び出しは歩みに添え、付録に全部並べる。

### LLM の分担

章の文・各歩の説明・機能の名前（「ログイン機能」のような機能要件の言葉）は、後の Issue で裏のエージェントが書く（[ADR 0044](0044-architect-agent-behind-the-guide.md) と同じ作り：決まった材料・形の固定・地図との照合・印・使い回し）。LLM が無くても、章と歩みとコードの場所までは出る。

## 選ばなかったもの

- 機能を 1 つ選んで自分でたどってもらう（今のガイド）：初心者には負担が大きく、たどり終えても全体を読んだか分からない
- 全部の入口に章を作る：同じ関数の説明がくり返され、量が増えるだけになる。説明済みにしてリンクする
- LLM にリポジトリ全体の教科書を書かせる：大きいリポジトリで抜けが出る。数えられない

## 影響

- サーバーに `GET /api/maps/{id}/course` と `GET /api/maps/{id}/course/{chapter}`、CLI に `tansaku course` を足す
- 画面のロードマップの見方は、教科書の章ごとのページに置きかえる（Web UI と分担。左の欄の並べ替えは ADR 0050）
- 今のロードマップ（[ADR 0031](0031-reading-roadmap-from-map.md)）の選び方は、候補の入口と共通の部品の選び方として教科書が使う。画面では「入口のえらび方」として資料に下げる

## 出典

- C. E. Hmelo-Silver, M. G. Pfeffer, "Comparing expert and novice understanding of a complex system from the perspective of structures, behaviors, and functions," *Cognitive Science* 28(1), 2004.
- J. Sweller, G. A. Cooper, "The use of worked examples as a substitute for problem solving in learning algebra," *Cognition and Instruction* 2(1), 1985.
- A. Renkl, R. K. Atkinson, U. H. Maier, R. Staley, "From example study to problem solving: smooth transitions help learning," *J. Experimental Education* 70(4), 2002.
- S. Kalyuga, "Expertise Reversal Effect and Its Implications for Learner-Tailored Instruction," *Educational Psychology Review* 19, 2007.
- [教科書の設計](../design/course.md)
