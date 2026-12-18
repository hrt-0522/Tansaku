"""口（ports）：取り込み・読む役・フレームワーク・置き場・LLM。中身はアダプターが持つ。

形を変えるときは ADR を足す（docs/architecture/contracts.md）。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

from tansaku.domain.intake import Spec
from tansaku.domain.map import CodeMap, Edge, EdgeKind, EntryPoint, MapKey
from tansaku.languages.go import File as GoFile
from tansaku.languages.python.facts import ModuleFacts
from tansaku.languages.python.resolver import Resolver
from tansaku.languages.python.scope import Scope
from tansaku.languages.rust import Module as RustModule
from tansaku.languages.typescript import Module


class StoreBusy(RuntimeError):
    """置き場のファイルを、ほかのプロセス（別の Tansaku）が使っていて開けない。"""


class GraphStore(Protocol):
    """地図の置き場。置き場の道具の言葉（SQL など）を外に出さない。"""

    def save(self, key: MapKey, code_map: CodeMap) -> None:
        """地図を残す。同じ鍵の地図があれば置き換える。"""
        ...

    def load(self, key: MapKey) -> CodeMap | None: ...

    def has(self, key: MapKey) -> bool: ...

    def reach(
        self,
        key: MapKey,
        entries: Iterable[str],
        kinds: frozenset[EdgeKind],
        *,
        max_depth: int | None = None,
    ) -> dict[str, int]:
        """入口から選んだ種類のつながりでたどり、届いた点と最短の深さを返す。

        答えは domain.reach.reach と同じ。地図が無ければ KeyError。
        """
        ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class ToolSpec:
    """LLM に渡す道具。中身はプログラムが走らせる（ADR 0035）。答えは JSON にできる dict。"""

    name: str
    description: str
    input_schema: dict[str, Any]  # JSON Schema
    run: Callable[[dict[str, Any]], dict[str, Any]]


class GenerationError(StrEnum):
    """解説の失敗で公開できる原因（ADR 0081）。"""

    AUTHENTICATION = "authentication"
    MODEL_UNAVAILABLE = "model_unavailable"
    NETWORK = "network"
    IDLE_TIMEOUT = "idle_timeout"
    RATE_LIMIT = "rate_limit"
    INPUT_TOO_LARGE = "input_too_large"
    UNKNOWN = "unknown"


class LlmFailed(RuntimeError):
    """LLM が答えを返せなかった。文に認証の値は入れない。"""

    def __init__(
        self, message: str = "", *, code: GenerationError = GenerationError.UNKNOWN
    ) -> None:
        super().__init__(message)
        self.code = code


class LlmBusy(LlmFailed):
    """LLM の利用の上限に当たった（Issue #268）。数を絞って頼み直せば通ることがある。

    resets_at は、使える枠が戻る時刻（UNIX 時間）。分かれば入る。
    """

    def __init__(
        self,
        message: str,
        *,
        resets_at: int | None = None,
        exhausted: bool = False,
        code: GenerationError = GenerationError.RATE_LIMIT,
    ) -> None:
        super().__init__(message, code=code)
        self.resets_at = resets_at
        self.exhausted = exhausted  # 時刻が不明でも、枠切れが確定している


class ChatModel(Protocol):
    """チャットの LLM（ADR 0035）。渡した道具だけを使わせ、組み込みの道具は持たせない。

    env は LLM の認証。子のプロセスの環境にだけ入れる（ADR 0034）。
    """

    async def ask(
        self, *, system: str, prompt: str, tools: list[ToolSpec], env: dict[str, str]
    ) -> str: ...


class AgentModel(Protocol):
    """裏で動くエージェントの LLM（ADR 0044）。渡した道具だけを使わせ、答えは schema の形で返す。

    形の答えが無ければ LlmFailed。env は LLM の認証（ADR 0034）。
    """

    async def run(
        self,
        *,
        system: str,
        prompt: str,
        tools: list[ToolSpec],
        env: dict[str, str],
        schema: dict[str, Any],
        max_turns: int,
    ) -> dict[str, Any]: ...


class InsightStore(Protocol):
    """LLM の解説と、リポジトリごとのソースを送る許可の置き場（ADR 0044）。

    解説は（種類・鍵・指紋）で 1 つ。同じ鍵で残すと置き換える。
    """

    def get(self, kind: str, key: str, digest: str) -> dict[str, Any] | None: ...

    def put(self, kind: str, key: str, digest: str, payload: dict[str, Any]) -> None: ...

    def prune(self, kind: str, repo: str, keep: set[str]) -> int:
        """そのリポジトリのその種類の解説のうち、keep に無い鍵を消す。消した数を返す（Issue #210）。"""
        ...

    def latest(self, kind: str, key: str) -> dict[str, Any] | None:
        """指紋を問わず、その鍵で最後に残した解説（書き直しの間、画面に出す。Issue #274）。"""
        ...

    def has(self, kind: str, key: str) -> bool:
        """指紋を問わず、その鍵の解説が前にあるか（書き直しか初めてかを見分ける。Issue #204）。"""
        ...

    def consent(self, repo: str) -> bool | None:
        """まだ決めていなければ None。"""
        ...

    def set_consent(self, repo: str, allow: bool) -> None: ...

    def forget_repo(self, repo: str) -> None:
        """そのリポジトリの解説（鍵が「repo\\0名前」）と許可を消す（Issue #190）。"""
        ...


class CredentialStore(Protocol):
    """秘密の値（LLM の認証）の置き場（ADR 0034）。既定は OS のキーチェーン。

    使えないときは CredentialStoreUnavailable を出す。値を文やログに出さない。
    """

    def get(self, name: str) -> str | None: ...

    def set(self, name: str, value: str) -> None: ...

    def delete(self, name: str) -> None:
        """無いものを消しても落ちない。"""
        ...


@dataclass
class ParsedSources:
    python: list[ModuleFacts]
    typescript: dict[str, Module]
    go: list[GoFile]
    rust: list[RustModule]


class SourceParser(Protocol):
    """読む役：作業フォルダの 対象ファイルを読み、言語の事実を返す。"""

    def parse(self, root: Path) -> ParsedSources | list[ModuleFacts]: ...


@dataclass(frozen=True)
class Origin:
    """ワークスペースの出どころ。画面と API に出す。鍵は入れない。"""

    kind: str  # git か local
    source: str  # 利用者が渡したもの（URL か手元のパス）
    ref: str | None
    commit: str | None  # 取り込んだコミット。git でない手元のフォルダは None
    excluded: dict[str, int]  # 除いた理由ごとの数（domain.intake.REASONS）
    samples: dict[str, list[str]]  # 除いたファイルの例（理由ごとに 20 まで）


@dataclass(frozen=True)
class Workspace:
    """Tansaku が持つ作業フォルダ（ADR 0041）。読む役はここだけを読む。"""

    root: Path
    repo: str  # 地図の鍵の「リポジトリ」（手元は元の絶対パス、Git は git:<key>）
    origin: Origin
    lease: object | None = field(default=None, compare=False, repr=False)  # 参照中のコピーを保つ


@dataclass(frozen=True)
class SourceRecord:
    """開いた地図の記録（ADR 0043）。サーバーを立て直しても、ここから一覧と地図を読み戻す。"""

    id: str  # 地図の id（API の {id}）
    root: str  # ワークスペースの場所
    origin: Origin
    key: MapKey  # 置き場の地図の鍵
    summary: dict[str, Any]  # 地図の数（operations.summary）。一覧で地図を全部読まないため
    updated_at: str  # 最後に作った・使い回した時（ISO 8601）

    # 解析直後・復元時だけ渡す。地図の一覧や API には載せない（ADR 0088）。
    files: dict[str, str] | None = field(default=None, compare=False, repr=False)


class SourceRegistry(Protocol):
    """開いた地図の一覧の置き場。地図と同じ置き場（DuckDB）に持つ。"""

    def remember(self, record: SourceRecord) -> None:
        """同じ id があれば置き換える。"""
        ...

    def record(self, record_id: str) -> SourceRecord | None: ...

    def records(self) -> list[SourceRecord]:
        """新しい順。"""
        ...

    def forget(self, record_id: str) -> SourceRecord | None:
        """記録と、その学んだ記録と地図を消す（Issue #190）。消した記録を返す。無ければ None。

        同じ鍵の地図を使うほかの記録があれば、その地図は残す。同じリポジトリを使う記録が
        ほかに無ければ、そのリポジトリの古い中身の地図もすべて消す。
        """
        ...

    def close(self) -> None: ...


class ProgressStore(Protocol):
    """地図ごとの学んだ記録（ガイドの進み具合・答え・読んだ印。Issue #112）。

    値は JSON にできるもの。形は画面が決め、置き場は形を問わない。
    """

    def put_progress(self, map_id: str, key: str, value: Any, updated_at: str) -> None:
        """同じ（地図・鍵）があれば置き換える。"""
        ...

    def progress(self, map_id: str) -> dict[str, tuple[Any, str]]:
        """鍵 → （値・最後に残した時）。"""
        ...

    def delete_progress(self, map_id: str, key: str) -> None:
        """無いものを消しても落ちない。"""
        ...

    def close(self) -> None: ...


class FetchFailed(RuntimeError):
    """取り込めなかった（つながらない・ref が無いなど）。文に鍵は入れない。"""


class GitAuthFailed(FetchFailed):
    """リポジトリが無いか、非公開で鍵が要る・違う。"""


class RepoTooLarge(RuntimeError):
    """取り込むものが上限を超えた。"""


class GitUnavailable(RuntimeError):
    """git のコマンドが無い。"""


class RepositorySource(Protocol):
    """取り込みの口（ADR 0041）。取り込み元から、Tansaku が持つワークスペースを用意する。

    元は書き換えない。何を入れて何を除くかは domain.intake の決まりに従い、除いた数を返す。
    """

    def prepare(self, spec: Spec) -> Workspace: ...


class SourceFiles(Protocol):
    """取り込んだフォルダのファイルの中身（画面でソースを見せるため。LLM には送らない）。"""

    def read_text(self, root: Path, rel: str) -> str: ...


class SourceSnapshot(Protocol):
    """取り込んだ中身の指紋。同じ中身なら同じ指紋（地図の鍵の commit に使う。ADR 0026）。"""

    def fingerprint(self, root: Path) -> str: ...


class FrameworkAdapter(Protocol):
    """フレームワークのアダプター（ADR 0009）。"""

    name: str

    def prepare(self, facts: list[ModuleFacts], resolver: Resolver) -> None:
        """結ぶ前に、フレームワークが分かる型を教える。"""
        ...

    def detect(
        self, facts: list[ModuleFacts], resolver: Resolver
    ) -> tuple[list[EntryPoint], list[Edge]]:
        """入口と、フレームワークが隠すつながりを返す。"""
        ...


class ScopeReader(Protocol):
    """読む役：1 つのファイルの文から、ある定義（行の範囲）の中身を取り出す（ADR 0048）。

    見つからなければ None。同じ答えを何度も返すことがあるので、呼ぶ側は書き換えない（Issue #218）。
    """

    def inside(
        self, text: str, line_start: int, line_end: int, *, path: str = "", name: str = ""
    ) -> Scope | None: ...

    def binds_local(self, source: str, name: str) -> bool:
        """渡した関数の抜粋で、名前にローカルな値を入れているか。"""
        ...

    def constant_filenames(self, source: str) -> tuple[set[str], str]:
        """固定したファイル名と、名前の部分一致に使う抜粋。"""
        ...

    def http_headers(self, source: str) -> tuple[set[str], str]:
        """関数で読み書きする HTTP ヘッダー名と、キーやコメントを除いた名前照合用の抜粋。"""
        ...
