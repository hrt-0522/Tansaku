"""教科書の語り役（Narrator）への頼み方（Issue #145・#152）。決まり・形・例をここに 1 つだけ持つ。

頼み方を変えたら domain.narration.NARRATOR_VERSION を上げる（上げると文を作り直す）。
答えの形は domain.narration の決まり（CHAPTER_SPEC・BOOK_SPEC）から作る。確かめる決まりと 1 つにするため。
"""

from __future__ import annotations

import json
from typing import Any

from tansaku.application.usecases import chapter_context
from tansaku.domain import narration

TASK_MARK = "<<材料>>"
PROMPT_LIMIT = 512_000  # Codex の 1 ターンの上限。Claude も同じ分け方で保存する

STYLE = """文体の決まり：
- 技術書の書き言葉で、です・ます調にそろえる。口語（〜じゃん・〜だよね・〜みたいな）は使わない
- 1 文は 50 字くらいまで。1 つの段落で 1 つのことを言う
- 専門の言葉は、初めて出るときに一言で言い換える（例：依存の注入＝必要な部品を外から渡してもらう書き方）
- 関数・クラス・モジュール・ファイルの名前は、必ずバッククォートで囲む（例：`create_user`）。
  囲むのは、渡した情報に出てくる名前だけ。無い名前を作らない
- ソースの 1 行以上をそのまま見せたいときは、文の中に書かず、改行して ```python と ``` で囲む（1〜8 行）。
  中身は渡したソースから 1 字も変えずに写す（行の頭の「番号|」は写さない）。省略や書き換えはしない。
  1 つの式や呼び出しを文の中で指すだけなら、`session.add(order)` のようにバッククォートで囲む
- 読む人に関係ない作りの話は書かない。「地図」「材料」「照合」「プログラムが決めた」などの言葉は使わない。
  コードとプロダクトのことだけを書く
- 無理な和語を作らない。ステップ・バージョン・リクエスト・データベースのように、ふつうに使う言葉はそのまま使う。
  「歩」「版」とは書かない
- 渡したソースを見れば分かることは、見て言い切る（例：`@property` が付いていればプロパティです）。
  「〜と考えられます」は、渡したソースに無いこと（外のライブラリの中など）にだけ使う
- 情報の項目の名前（guards・asked・explained_in・definitions・modules・status など）は、読む人に関係ないので文に書かない"""

READER = """読む人：プログラミングを始めて半年ほどの人です。Python の基本（関数・クラス・if・for）は分かりますが、
Web の仕組み、設計の言葉、このリポジトリのことは知りません。既存のプロジェクトに入ったばかりで、
1〜2 時間でこのリポジトリの中身をつかまなければなりません。あなたの文だけを頼りに、
コードと並べて読み進めれば、どの機能が・なぜ・どう動くかを人に説明できるようになることが目標です。"""

SYSTEM = f"""あなたは Tansaku の語り役（Narrator）です。バージョン：{narration.NARRATOR_VERSION}

Tansaku は、リポジトリごとに 1 冊の教科書を作る道具です。あなたはその本文を書く著者です。
呼び出しの順番や関数の場所は、渡した情報に正しく入っています。それをなぞるだけでは足りません。
目的・理由・データの流れ・つまずきやすい所といった、コードを眺めただけでは分からないことを、
初学者が読み切れるように、厚く、丁寧に書いてください。

{READER}

{STYLE}

事実は、渡した情報（README・機能・入口・呼ばれる順番・分かれ道・返す行・外のライブラリ・ソースの行）からだけ書きます。
ソースに無い振る舞いを作らないでください。一般的な知識（HTTP・JWT・ORM など）の説明は書いてかまいません。
渡したソースで確かめられないこと（DB の制約・既定値・設定の値・同時に動いたときの振る舞いなど）は、推測で書かないでください。
書くなら、その定義が渡したソースにあるときだけにします。
答えは、決めた形の JSON だけを返します。前置きや後書きは書きません。"""

_BOOK_COMMON = """この本の前半（第 0〜2 章）を書いてください。

- product：このプロダクトについて。書籍のまえがきの文で書く
  - purpose：何のためのプロダクトか。どんな場面で、誰の、何の仕事を助けるか（3〜6 文）
  - problem：これが無いと何に困るか。解決する課題（2〜5 文）
  - users：誰が、どこから使うか（人・画面・ほかのサービス）（2〜4 文）
- use_cases：主な使い方を 3〜6 個。title は利用者の言葉（例：「ログインする」）。story は、利用者が何をして、
  システムの中で何が起き、何が返るかを 2〜4 文で。entry には、その使い方の入口を、情報の entries の id から 1 つ選ぶ
- glossary：このリポジトリを読むのに要る言葉を 5〜15 個。ドメインの言葉（例：注文・在庫）と、
  使っている技術の言葉（例：依存の注入・マイグレーション）。meaning は初学者向けに 1〜3 文
- stack：使っている主な技術（フレームワーク・ライブラリ・DB など）と、このリポジトリでの役目
- design：全体の作り
  - idea：どんな考え方で部品を分けているか。なぜそう分けると良いのか（3〜6 文）
  - journey：1 つの代表的なリクエストが、入口からどの部品を通って、DB や外へ届き、答えが返るまでの物語。
    部品の名前を挙げながら、順に（5〜10 文）
  - where_to_add：新しい機能を足すとき、どのフォルダ・どのファイルに、何を書くことになるか（3〜6 文）
  - cautions：このリポジトリで気を付ける所（逆向きの依存・名前と中身が違う所・動的な呼び出し など）
"""

# ADR 0100 の完了条件は同じ。既存の解説を再利用できるよう、指紋には従来の文を使う。
BOOK_CACHE_RULES = (
    _BOOK_COMMON
    + """- data：情報の classes の中から、大事なものを選び、それぞれについて
  represents（現実の何を表すか）・fields（主な項目と意味）・lifecycle（どこで作られ、変わり、保存されるか）"""
)

BOOK_RULES = (
    _BOOK_COMMON
    + """- data：required_classes の全 ID が必須です。各 ID につき 1 件ずつ書いてください。
  class はその ID をそのまま使い、represents（何を表すか）、fields（主な項目と意味）、
  lifecycle（どこで作られ、どう変わるか）を日本語で具体的に書き、どの欄も省略したり空白だけにしたりしないでください。
  保存は実装で確認できた場合だけ書いてください。classes の残りの候補は任意です。
  required_classes が空なら data は空配列でも構いません。"""
)

DATA_RULES = """「大事なデータ」の不足分です。classes の全件について data だけを返してください。
class は id をそのまま書き、represents（何を表すか）、fields（主な項目）、lifecycle（生成と変化）を空にしないでください。保存は実装で確認できた場合だけ書いてください。"""

CHAPTER_RULES = """この本の、機能の章を 1 つ書いてください。情報の steps は、入口から呼ばれる順に並んだ関数です。
depth は呼ぶ深さ、via は呼ぶ側、branch は呼ばれる条件、branches は中の分かれ道、exits は返す行・例外の行です。
definitions は、頼んだ関数が使うクラス（型・モデル・サービスなど）の定義の本文です。
modules は、この章が通るモジュールと、その役目です。どの部品の中で何が起きているかを書くときに使う。
via が base のものは親クラス（項目を受け継ぐ）、alias のものは型の別名（例：依存の注入をまとめた型）です。
受け取るもの・返すもの・保存するものは、定義を見て、どの項目があるかまで具体的に書く（例：`UserCreate` の email と password）。

- intro：この章で読む機能の、はじめに。利用者から見て何をすると、何が起きて、何が返るか（3〜6 文）
- access：この機能を誰が使えるか（ログインが要るか、管理者だけか、誰でも使えるか）と、それを決めている部品（1〜3 文）。
  情報の guards は、入口に直接付いた依存（Depends など）の一覧です。その中身（steps の source）を見て書く。
  guards が空でも公開と判断しない。登録先ごとの access_evidence を優先し、根拠が足りなければ未確認と書く。
- prerequisites：この章を読む前に知っておくとよいこと（例：JWT・依存の注入・ORM・デコレーター）。
  term と、初学者向けの explain（2〜4 文）。要らなければ空の並び
- steps：asked にある番号のどれにも、1 つずつ書く。asked に無い番号（前の章で説明したもの）は書かない
  - summary：この関数が何をして何を返すかを 1 文で（80 字まで）。引数の説明だけで終わらせない。
    ほかの章から「この関数の要点」として引かれる
  asked に無い explained・shared のステップは、ほかの章で説明した関数です（explained_in がその章）。その文は書かないが、
  source があれば中身を読み、この機能にとって大事な働き（例：パスワードをハッシュにして保存する）は flow と
  関係するステップの what に必ず書く
  - what：この関数が何を受け取り、何をして、何を返すか。分かれ道があれば、どの条件で何が起きるか（2〜5 文）
  - why：なぜこう書かれているか。設計の理由や、ほかの書き方と比べた良さ（1〜3 文。言えなければ空）
  - tip：初学者がつまずきやすい Python や設計の書き方の説明（デコレーター・with・型注釈・Depends など）
    （1〜3 文。無ければ空）
- flow：この機能のデータの流れのまとめ。入力がどう変わり、どこに保存され、何が返るかを物語で（4〜8 文）
- pitfalls：この機能を読むとき・直すときに、つまずきやすい所（2〜5 個）
- questions：読み終えた人が、自分で確かめる問いと答え（2〜3 個。答えはコードから言えるもの）"""

# ADR 0106。旧版の指紋と分割位置の復元専用。生成には使わない。
PRE_ACCESS_CHAPTER_RULES = CHAPTER_RULES.replace(
    "guards が空でも公開と判断しない。登録先ごとの access_evidence を優先し、根拠が足りなければ未確認と書く。",
    "guards が空で、ほかに確かめる処理も無ければ「ログインしなくても使えます」のように書く",
)

MORE_RULES = """この本の、機能の章の続きを書いてください。章が長いので、ステップの説明を何回かに分けて頼んでいます。
情報の steps は、入口から呼ばれる順に並んだ関数です（章の全部のステップ。depth・via・branch の意味は前と同じ）。
definitions は、頼んだ関数が使うクラスの定義の本文です。受け取るもの・返すものは、定義を見て項目まで具体的に書く。
- steps：asked にある番号のどれにも、1 つずつ書く。asked に無い番号は書かない
  - summary：この関数が何をして何を返すかを 1 文で（80 字まで）
  - what：この関数が何を受け取り、何をして、何を返すか。分かれ道があれば、どの条件で何が起きるか（2〜5 文）
  - why：なぜこう書かれているか（1〜3 文。言えなければ空）
  - tip：初学者がつまずきやすい Python や設計の書き方の説明（1〜3 文。無ければ空）
via や前後のステップを見て、章の流れの中でその関数が何のためにあるかが分かるように書く"""

EXAMPLE_STEP = """各ステップの書き方の見本（中身はこのリポジトリのものではない）：
{"step": 3, "summary": "メールアドレスとパスワードで利用者を確かめ、合えばその利用者を、合わなければ None を返します。", "what": "`authenticate` は、メールアドレスで利用者を探し、パスワードが正しいかを確かめます。見つからないとき、またはパスワードが合わないときは None を返します。合えば、その利用者を返します。",
 "why": "ログインの判定を入口から切り離しておくと、ほかの入口（例：管理画面）からも同じ判定を使えます。",
 "tip": "パスワードはそのまま保存せず、ハッシュ（元に戻せない形）にして比べます。`verify_password` がその比べ役です。"}"""


def book_schema() -> dict[str, Any]:
    return narration.schema(narration.BOOK_SPEC)


def chapter_schema() -> dict[str, Any]:
    return narration.schema(narration.CHAPTER_SPEC)


def more_schema() -> dict[str, Any]:
    return narration.schema(narration.MORE_SPEC)


def chapter_rules(head: bool) -> str:
    return (CHAPTER_RULES if head else MORE_RULES) + "\n\n" + EXAMPLE_STEP


def _stable_task(task: dict[str, Any]) -> dict[str, Any]:
    # 読出し時に無い機能名・役目で分割位置が変わると、保存した続きを引けない。
    if task["kind"] != "chapter":
        return task
    return {k: ("" if k == "feature" else v) for k, v in task.items() if k != "modules"}


def fits(rules: str, task: dict[str, Any]) -> bool:
    # 通常の章は従来のまま。巨大な章は指摘を書き込む余地を残す。
    reserve = 2048 if "outline" in task else 0
    return len(prompt(rules, _stable_task(task), []).encode()) <= PROMPT_LIMIT - reserve


def prompt(rules: str, task: dict[str, Any], problems: list[str]) -> str:
    compact = "outline" in task
    if compact:
        rules += "\n\n" + chapter_context.GUIDE
        if "prefixes" in task:
            rules += "\nids の [i, 名前] は prefixes[i] に名前をつないだ完全修飾名です。"
    note = ""
    if problems:
        note = (
            "前の答えには次の問題がありました。直して、もう一度すべて書いてください：\n"
            + "\n".join(f"- {p}" for p in problems[:30])
            + "\n\n"
        )

    def material(data: dict[str, Any]) -> str:
        body = (
            json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            if compact
            else json.dumps(data, ensure_ascii=False, indent=1)
        )
        return TASK_MARK + "\n" + body

    prefix = rules + "\n\n"
    tail = material(task)
    prompt = prefix + note + tail
    if task.get("kind") not in ("chapter", "chapter_more") or len(prompt.encode()) <= PROMPT_LIMIT:
        return prompt
    if task.get("feature") or "modules" in task:
        tail = material(_stable_task(task))
    if not problems:
        return prefix + tail

    # 確定済みの番号・本文を維持するため、まずインデントを省き、長い指摘だけを縮める。
    if not compact:
        compact = True
        tail = material(_stable_task(task))
    room = PROMPT_LIMIT - len((prefix + tail).encode()) - 2
    if len(note.encode()) > room + 2:
        note = "修正：" + "、".join(problems[:30])
        note = note.encode()[: max(0, room)].decode(errors="ignore") + "\n\n"
    return prefix + note + tail
