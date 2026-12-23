"""サーバーの API（HTTP）。中は application の操作をそのまま呼ぶ（ADR 0015）。

127.0.0.1 だけで待つ前提。対象のコードは動かさない（読むだけ）。形は docs/design/api.md。
"""

from __future__ import annotations

import asyncio
import hashlib
import tempfile
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import asdict, dataclass
from itertools import chain
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StrictBool

from tansaku.adapters import memory_pressure
from tansaku.adapters.parsing.scope_python import TreeSitterScopeReader
from tansaku.adapters.secrets.keyring_store import KeyringCredentialStore
from tansaku.adapters.source.local import LocalSourceFiles
from tansaku.adapters.source.verified_git import FingerprintMismatch, verified_sources
from tansaku.adapters.source.workspace import hold, locked, retire
from tansaku.adapters.store.insight_duckdb import DuckDbInsightStore
from tansaku.adapters.store.memory import MemoryGraphStore, MemoryInsightStore
from tansaku.application.ports import (
    AgentModel,
    ChatModel,
    CredentialStore,
    FetchFailed,
    GenerationError,
    GitAuthFailed,
    GitUnavailable,
    InsightStore,
    LlmBusy,
    LlmFailed,
    Origin,
    RepositorySource,
    RepoTooLarge,
    SourceRecord,
    StoreBusy,
)
from tansaku.application.usecases import (
    chat,
    code,
    guide,
    impact,
    incremental,
    narrator,
    reading_changes,
    script_selection,
    verified_diff,
)
from tansaku.application.usecases import credentials as cred
from tansaku.application.usecases import insight as insights
from tansaku.application.usecases import operations as ops
from tansaku.application.usecases import progress as prog
from tansaku.application.usecases.course import course
from tansaku.application.usecases.pool import START, when_text
from tansaku.application.usecases.source_tool import Reader
from tansaku.application.usecases.zoom import ZoomNotReady
from tansaku.domain.intake import GitSpec, SourceRejected, Spec, classify_source
from tansaku.domain.map import CodeMap
from tansaku.domain.readings import Readings
from tansaku.entrypoints.composition import (
    forget_record,
    index_and_remember,
    list_records,
    load_record,
    open_source,
    remove_workspace,
    with_store,
    workspaces_dir,
)
from tansaku.entrypoints.server.folders import PickerUnavailable, mac_choose_folder

if TYPE_CHECKING:
    from tansaku.adapters.llm.codex import CodexModel


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


@dataclass
class _Loaded:
    id: str
    root: Path
    code_map: CodeMap
    origin: Origin
    repo: str  # 地図の鍵のリポジトリ。ソースを送る許可はこれごと
    updated_at: str | None = None
    lease: object | None = None
    files: dict[str, str] | None = None
    scripts: script_selection.Selection | None = None
    legacy_map: bool = False


class MapRequest(BaseModel):
    source: str | None = None  # URL か手元のフォルダ（ADR 0041）
    path: str | None = None  # 前の形。source が無いときだけ使う
    ref: str | None = None


class ProgressRequest(BaseModel):
    value: Any = None


class GitTokenRequest(BaseModel):
    host: str
    value: str


class Group(BaseModel):
    name: str
    places: list[str]


class Arrow(BaseModel):
    src: str
    dst: str


class ReflexionRequest(BaseModel):
    groups: list[Group]
    arrows: list[Arrow]


Provider = Literal["claude", "codex"]


class ProviderRequest(BaseModel):
    provider: Provider


class ReadingVersion(BaseModel):
    commit: str | None
    fingerprint: str


class ChangeRequest(ProviderRequest):
    file: str
    previous: ReadingVersion
    current: ReadingVersion

    def preview_token(self, map_id: str, diff: verified_diff.Diff) -> str:
        return diff.token(
            self.provider, map_id, self.previous.model_dump_json(), self.current.model_dump_json()
        )


class ExplanationRequest(ChangeRequest):
    preview: str | None = None
    allow_previous: StrictBool = False


class ScriptRequest(BaseModel):
    provider: Provider = "claude"
    excluded: list[str]


class ConsentRequest(BaseModel):
    provider: Provider = "claude"
    allow: bool


class ChooseRequest(BaseModel):
    start: str | None = None


class LlmRequest(BaseModel):
    kind: str
    value: str


class ChatTurn(BaseModel):
    role: str
    text: str


class ChatRequest(BaseModel):
    provider: Provider = "claude"
    question: str
    context: dict[str, str | int | None] = {}
    history: list[ChatTurn] = []


def _default_chat() -> ChatModel:
    # SDK は大きいので、チャットを使うときだけ読む
    from tansaku.adapters.llm.agent_sdk import AgentSdkChatModel

    return AgentSdkChatModel()


def _default_architect() -> AgentModel:
    from tansaku.adapters.llm.agent_sdk import AgentSdkArchitectModel

    return AgentSdkArchitectModel()


BUSY_RETRY = 10 * 60  # 戻る時刻が分からない込み合いで止まったとき、始め直すまでの秒


_FAILURE_MESSAGES = {
    GenerationError.AUTHENTICATION: "AI の認証を確認してください",
    GenerationError.MODEL_UNAVAILABLE: "指定されたモデルを利用できません",
    GenerationError.NETWORK: "通信に失敗しました。もう一度お試しください",
    GenerationError.IDLE_TIMEOUT: "Codex から 110 秒間応答がありませんでした。もう一度お試しください",
    GenerationError.RATE_LIMIT: "AI の利用上限に達しました",
    GenerationError.INPUT_TOO_LARGE: "解説の入力が送信サイズの上限を超えました",
    GenerationError.UNKNOWN: "解説を作れませんでした",
}


class InsightJobs:
    """解説を作る仕事（ADR 0044）。地図ごとに 1 つだけ、別のスレッドで走らせる。"""

    def __init__(self, resume_margin: float = 60.0) -> None:
        self.state: dict[str, dict[str, Any]] = {}
        self.threads: dict[str, threading.Thread] = {}
        self.lock = threading.Lock()
        # 枠を使い切って止まった仕事を、枠が戻る時刻に始め直す（Issue #277）
        self.resume_margin = resume_margin
        self.timers: dict[str, threading.Timer] = {}

    def cancel_resume(self, map_id: str) -> None:
        t = self.timers.pop(map_id, None)
        if t is not None:
            t.cancel()

    def _resume_later(self, map_id: str, work: Any, resets_at: int) -> None:
        self.cancel_resume(map_id)
        delay = max(0.0, resets_at - time.time()) + self.resume_margin
        prev = self.threads.get(map_id)

        def again() -> None:
            if prev is not None and prev is not threading.current_thread():
                prev.join()  # 止まった仕事が片付いてから始め直す
            self.start(map_id, work, reservation=t)

        t = threading.Timer(delay, again)
        t.daemon = True
        self.timers[map_id] = t
        t.start()

    def running(self, map_id: str) -> bool:
        t = self.threads.get(map_id)
        return t is not None and t.is_alive()

    def busy(self) -> bool:
        """どれかの地図で、解説を作る仕事が走っているか（常駐の更新はこの間待つ）。"""
        return any(t.is_alive() for t in list(self.threads.values()))

    def start(self, map_id: str, work: Any, *, reservation: threading.Timer | None = None) -> None:
        with self.lock:
            if reservation is not None and self.timers.get(map_id) is not reservation:
                return
            if self.running(map_id):
                return
            self.cancel_resume(map_id)
            self.state[map_id] = {
                "status": "running",
                "error": None,
                "done": 0,
                "total": 0,
                "steps": None,
                "resume_at": None,
            }

            def progress(done: int, total: int) -> None:
                self.state[map_id].update(done=done, total=total)

            def steps(items: list[dict[str, Any]]) -> None:
                self.state[map_id]["steps"] = items

            def fail(
                cause: GenerationError | LlmFailed,
                *,
                message: str | None = None,
                resume_at: int | None = None,
            ) -> None:
                code = cause.code if isinstance(cause, LlmFailed) else cause
                state = self.state[map_id]
                failed = [s["id"] for s in state["steps"] or [] if s["status"] == "failed"]
                # 別の組の検証が始まっていても、この 2 手順で LLM を呼ぶのは modules だけ。
                if failed == ["modules", "verify"] and isinstance(cause, LlmFailed):
                    failed = ["modules"]
                state.update(
                    status="failed",
                    error=message or _FAILURE_MESSAGES[code],
                    failed_step=failed[0] if len(failed) == 1 else None,
                    error_code=code,
                    retryable=resume_at is not None
                    or code in (GenerationError.NETWORK, GenerationError.IDLE_TIMEOUT),
                    resume_at=resume_at,
                )

            def main() -> None:
                try:
                    asyncio.run(work(progress, steps))
                    self.state[map_id].update(status="done", error=None)
                except asyncio.CancelledError:
                    fail(GenerationError.UNKNOWN, message="解説の作成を中止しました")
                except LlmBusy as exc:
                    # できた分は残っている。枠が戻る時刻に、足りない分だけ作り直す。
                    # 戻る時刻が分からない込み合いは、BUSY_RETRY 秒あとに始め直す
                    at = exc.resets_at or int(time.time() + BUSY_RETRY)
                    when = when_text(at)
                    reason = _FAILURE_MESSAGES[exc.code]
                    fail(
                        exc,
                        message=f"{reason}。{when}に自動で続きを作ります"
                        "（アプリを開いている間。「続きを作る」でも始められます）",
                        resume_at=at,
                    )
                    self._resume_later(map_id, work, at)
                except LlmFailed as exc:
                    fail(exc)
                except cred.NoCredential:
                    fail(GenerationError.AUTHENTICATION)
                except Exception:  # noqa: BLE001 例外の型名・本文は公開しない
                    fail(GenerationError.UNKNOWN)

            t = threading.Thread(target=main, name=f"insight-{map_id}", daemon=True)
            self.threads[map_id] = t
            t.start()

    def wait(self, timeout: float | None = 30) -> None:
        for t in list(self.threads.values()):
            t.join(timeout)


def map_id_for(root: Path) -> str:
    """地図の id：フォルダの場所から決まる。同じフォルダなら同じ id。"""
    return hashlib.sha256(str(root.resolve()).encode()).hexdigest()[:16]


def map_id_for_spec(spec: Spec) -> str:
    """地図の id：手元は元のフォルダ、Git は（リポジトリ・ref）から決まる。"""
    if isinstance(spec, GitSpec):
        return hashlib.sha256(f"git:{spec.key}#{spec.ref or ''}".encode()).hexdigest()[:16]
    return map_id_for(Path(spec.path))


def create_app(
    cache_dir: Path | None = None,
    static_dir: Path | None = None,
    credentials: CredentialStore | None = None,
    chat_model: ChatModel | None = None,
    remote: RepositorySource | None = None,
    architect_model: AgentModel | None = None,
    insight_store: InsightStore | None = None,
    folder_chooser: Callable[[str | None], str | None] | None = None,
) -> FastAPI:
    app = FastAPI(title="Tansaku", version="0.0.1")
    secrets: CredentialStore = credentials or KeyringCredentialStore()
    if insight_store is None:
        if cache_dir is not None:
            cache_dir.mkdir(parents=True, exist_ok=True)
            insight_store = DuckDbInsightStore(cache_dir / "maps.duckdb")
        else:
            insight_store = MemoryInsightStore()
    notes: InsightStore = insight_store
    jobs = InsightJobs()
    app.state.insight_jobs = jobs
    temporary = tempfile.TemporaryDirectory(prefix="tansaku-ws-") if cache_dir is None else None
    work_dir = Path(temporary.name) if temporary else workspaces_dir(cache_dir)
    maps: dict[str, _Loaded] = {}
    lock = threading.Lock()

    selection = cache_dir / "provider" if cache_dir else None
    provider = selection.read_text() if selection and selection.exists() else "claude"
    if provider not in ("claude", "codex"):
        raise ValueError("保存した送信先が不明です")
    codex_home = (cache_dir or Path.home() / ".tansaku").absolute() / "codex"
    switching = threading.RLock()
    chats = 0
    logging_in = False

    def require_provider(expected: str) -> None:
        if expected != provider:
            raise ApiError(
                409, "provider_changed", "送信先が変わりました。画面を再読み込みしてください"
            )

    def status() -> dict[str, Any]:
        if logging_in:
            return {
                "provider": "codex",
                "configured": False,
                "kind": None,
                "last4": None,
                "setup": "ChatGPT にログイン中です",
            }
        if provider == "claude":
            return cred.status(secrets)
        from tansaku.adapters.llm.codex import status as codex_status

        return codex_status(codex_home)

    def codex_model() -> CodexModel:
        from tansaku.adapters.llm.codex import CodexModel

        return CodexModel(codex_home)

    def repo_key(repo: str) -> str:
        return repo if provider == "claude" else "codex:" + repo

    @app.put("/api/settings/provider")
    def select_provider(req: ProviderRequest) -> dict[str, Any]:
        nonlocal provider
        with switching, jobs.lock:
            if req.provider != provider:
                if (
                    logging_in
                    or chats
                    or jobs.busy()
                    or any(t.is_alive() for t in jobs.timers.values())
                ):
                    raise ApiError(
                        409, "llm_busy", "ログイン・チャット・解説の完了または再開を待ってください"
                    )
                if selection:
                    tmp = selection.with_suffix(".tmp")
                    tmp.write_text(req.provider)
                    tmp.replace(selection)
                provider = req.provider
                jobs.state.clear()
            return {**status(), "provider": provider}

    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status, content={"error": {"code": exc.code, "message": exc.message}}
        )

    @app.exception_handler(RequestValidationError)
    async def _bad_request(_: Request, exc: RequestValidationError) -> JSONResponse:
        # FastAPI の既定は入れた値（input）を返す。認証の値を返さないように、場所だけ出す
        where = ", ".join(".".join(str(x) for x in e.get("loc", ())) for e in exc.errors())
        return JSONResponse(
            status_code=400,
            content={"error": {"code": "invalid_request", "message": f"形が違う：{where}"}},
        )

    @app.exception_handler(cred.CredentialStoreUnavailable)
    async def _no_keyring(_: Request, exc: cred.CredentialStoreUnavailable) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"error": {"code": "keyring_unavailable", "message": str(exc)}},
        )

    def publication_lock(map_id: str) -> Path:
        key = hashlib.sha256(map_id.encode()).hexdigest()[:16]
        return work_dir / f".publish-{key}.lock"

    def get(map_id: str) -> _Loaded:
        """メモリに無ければ、置き場（DuckDB）の記録から読み戻す（ADR 0043）。"""
        loaded = maps.get(map_id)
        if loaded is not None:
            return loaded
        with locked(publication_lock(map_id)):
            if map_id in maps:
                return maps[map_id]
            try:
                found = load_record(cache_dir, map_id)
            except StoreBusy as exc:
                raise ApiError(503, "cache_busy", str(exc)) from None
            if found is None:
                raise ApiError(404, "map_not_found", f"地図が無い：{map_id}")
            rec, code_map = found
            loaded = _Loaded(
                rec.id,
                Path(rec.root),
                code_map,
                rec.origin,
                rec.key.repo,
                rec.updated_at,
                hold(work_dir, Path(rec.root)),
                rec.files,
                legacy_map=rec.key.schema_version in (2, 8),
            )
            with lock:
                maps[map_id] = loaded
        return loaded

    def head(loaded: _Loaded) -> dict[str, Any]:
        return {
            "id": loaded.id,
            "root": str(loaded.root),
            "name": loaded.root.name,
            "summary": ops.summary(loaded.code_map),
            "origin": asdict(loaded.origin),
            "updated_at": loaded.updated_at,
        }

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        """生きているか。busy は解説を作る仕事が走っているか（ADR 0039 の更新が待つ）。"""
        return {"status": "ok", "busy": jobs.busy()}

    choose_folder = folder_chooser or mac_choose_folder

    @app.post("/api/fs/choose")
    def choose(req: ChooseRequest) -> dict[str, Any]:
        """Mac の Finder の選択の窓を出し、選んだフォルダを返す（Issue #125、ADR 0047）。やめたら path は null。"""
        try:
            return {"path": choose_folder(req.start)}
        except PickerUnavailable as exc:
            raise ApiError(501, "picker_unavailable", str(exc)) from None

    @app.get("/api/fs/dirs")
    def list_dirs(path: str | None = None) -> dict[str, Any]:
        """手元のフォルダの中のフォルダだけ（Issue #123、ADR 0046）。トップページのフォルダブラウザが使う。

        ブラウザのフォルダ選択は絶対パスを返さないので、手元のサーバーが一覧を返す。
        ファイルと隠しフォルダは返さない。サーバーは 127.0.0.1 だけで待つ。
        """
        base = Path(path).expanduser() if path else Path.home()
        base = base.resolve()
        if not base.exists():
            raise ApiError(404, "dir_not_found", f"フォルダが見つかりません：{base}")
        if not base.is_dir():
            raise ApiError(400, "not_a_directory", f"フォルダではありません：{base}")
        items: list[dict[str, Any]] = []
        try:
            children = list(base.iterdir())
        except OSError as exc:
            raise ApiError(403, "dir_unreadable", f"フォルダを読めません：{base}") from exc
        for c in children:
            if c.name.startswith("."):
                continue
            try:
                if not c.is_dir():
                    continue
                repo = (c / ".git").exists() or (c / "pyproject.toml").exists()
            except OSError:
                continue
            items.append({"name": c.name, "path": str(c), "repo": repo})
        items.sort(key=lambda i: i["name"].lower())
        parent = str(base.parent) if base.parent != base else None
        return {"path": str(base), "parent": parent, "items": items}

    @app.post("/api/maps")
    def create_map(req: MapRequest) -> dict[str, Any]:
        """取り込み元（URL か手元のフォルダ）をワークスペースに用意し、地図を作る（ADR 0041）。

        中身が同じなら置き場から使い回す。
        """
        text = req.source or req.path
        if not text:
            raise ApiError(
                400, "invalid_source", "取り込み元（URL か手元のフォルダ）を入れてください"
            )
        try:
            spec = classify_source(text, req.ref)
        except SourceRejected as exc:
            raise ApiError(400, "invalid_source", str(exc)) from None
        try:
            ws = open_source(
                spec, work_dir, lambda host: cred.git_token(secrets, host), remote=remote
            )
            map_id = map_id_for_spec(spec)
            with locked(publication_lock(map_id)):
                # v1 は以前の地図にあった候補だけを含める。地図を置き換える前に確定する。
                if notes.get("scripts", ws.repo + "\0scripts", "v1") is not None:
                    previous = load_record(cache_dir, map_id)
                    if previous and previous[0].key.repo == ws.repo:
                        with switching:
                            script_selection.Selection.load(previous[1], notes, ws.repo).save(
                                notes, ws.repo
                            )
                code_map, rec = index_and_remember(ws, cache_dir, map_id, ops.summary)
                loaded = _Loaded(
                    map_id,
                    ws.root,
                    code_map,
                    ws.origin,
                    ws.repo,
                    rec.updated_at if rec else None,
                    (ws.lease, temporary),
                    rec.files if rec else None,
                )
                with lock:
                    maps[loaded.id] = loaded
        except FileNotFoundError:
            raise ApiError(400, "path_not_found", f"フォルダが無い：{text}") from None
        except GitAuthFailed as exc:
            raise ApiError(401, "git_auth_failed", str(exc)) from None
        except FetchFailed as exc:
            raise ApiError(502, "fetch_failed", str(exc)) from None
        except RepoTooLarge as exc:
            raise ApiError(413, "repo_too_large", str(exc)) from None
        except GitUnavailable as exc:
            raise ApiError(503, "git_unavailable", str(exc)) from None
        except StoreBusy as exc:
            raise ApiError(503, "cache_busy", str(exc)) from None
        # 補助入口がある場合は以前の再開予約も止め、明示的な生成操作を待つ。
        with switching:
            if scripts(loaded).items:
                with jobs.lock:
                    jobs.cancel_resume(map_id)
                    if not jobs.running(map_id):
                        jobs.state.pop(map_id, None)
            elif notes.consent(repo_key(loaded.repo)) is not None and status()["configured"]:
                start_insights(loaded)
        return head(loaded)

    @app.get("/api/maps")
    def list_maps() -> dict[str, Any]:
        """置き場に残した記録（新しい順）と、置き場を持たないときのメモリの地図。"""
        try:
            records = list_records(cache_dir)
        except StoreBusy as exc:
            raise ApiError(503, "cache_busy", str(exc)) from None
        items = [
            {
                "id": r.id,
                "root": r.root,
                "name": Path(r.root).name,
                "summary": r.summary,
                "origin": asdict(r.origin),
                "updated_at": r.updated_at,
            }
            for r in records
        ]
        seen = {i["id"] for i in items}
        with lock:
            snapshot = list(maps.values())
        items += [head(m) for m in sorted(snapshot, key=lambda m: str(m.root)) if m.id not in seen]
        return {"total": len(items), "items": items}

    @app.get("/api/maps/{map_id}")
    def get_map(map_id: str) -> dict[str, Any]:
        return head(get(map_id))

    @app.delete("/api/maps/{map_id}")
    def delete_map(map_id: str) -> dict[str, Any]:
        """読み込んだリポジトリについて Tansaku が持つものを、まとめて消す（Issue #190）。

        一覧の記録・学んだ記録・地図・解説と許可・Tansaku のコピー。元のフォルダや
        リポジトリには触らない（消すのは置き場の workspaces の下だけ）。
        """
        with locked(publication_lock(map_id)):
            return delete_locked(map_id)

    def delete_locked(map_id: str) -> dict[str, Any]:
        if jobs.running(map_id):
            raise ApiError(
                409, "insights_running", "解説を作っている途中です。終わってから消してください"
            )
        with lock:
            loaded = maps.pop(map_id, None)
        rec: SourceRecord | None = None
        rest: list[SourceRecord] = []
        if cache_dir is not None:
            try:
                rec, rest = forget_record(cache_dir, map_id)
            except StoreBusy as exc:
                if loaded is not None:
                    with lock:
                        maps[map_id] = loaded
                raise ApiError(503, "cache_busy", str(exc)) from None
        else:
            for key in memory_progress.progress(map_id):
                memory_progress.delete_progress(map_id, key)
        if rec is not None:
            root, repo = Path(rec.root), rec.key.repo
        elif loaded is not None:
            root, repo = loaded.root, loaded.repo
        else:
            raise ApiError(404, "map_not_found", f"地図が無い：{map_id}")
        with lock:
            others = list(maps.values())
        keep = [Path(r.root) for r in rest] + [m.root for m in others]
        if root not in keep and not retire(work_dir, root):
            remove_workspace(work_dir, root, keep)
        if not any(r.key.repo == repo for r in rest) and not any(m.repo == repo for m in others):
            notes.forget_repo(repo)
            notes.forget_repo("codex:" + repo)
        jobs.state.pop(map_id, None)
        return {"deleted": map_id}

    @app.get("/api/maps/{map_id}/entries")
    def get_entries(
        map_id: str, framework: str | None = None, offset: int = 0, limit: int = ops.DEFAULT_LIMIT
    ) -> dict[str, Any]:
        return ops.entries(get(map_id).code_map, framework=framework, offset=offset, limit=limit)

    @app.get("/api/maps/{map_id}/flow")
    def get_flow(
        map_id: str, entry: str, depth: int | None = None, zoom: int = 2, external: bool = False
    ) -> dict[str, Any]:
        code_map = get(map_id).code_map
        try:
            return ops.flow_view(code_map, entry, depth=depth, zoom=zoom, external=external)
        except ZoomNotReady as exc:
            raise ApiError(400, "zoom_not_ready", str(exc)) from None
        except KeyError:
            raise ApiError(404, "entry_not_found", f"入口の点が地図に無い：{entry}") from None

    @app.get("/api/maps/{map_id}/io")
    def get_io(map_id: str, entry: str) -> dict[str, Any]:
        try:
            return ops.io_view(get(map_id).code_map, entry)
        except KeyError:
            raise ApiError(404, "entry_not_found", f"入口の点が地図に無い：{entry}") from None

    @app.get("/api/maps/{map_id}/unreachable")
    def get_unreachable(
        map_id: str, offset: int = 0, limit: int = ops.DEFAULT_LIMIT
    ) -> dict[str, Any]:
        return ops.unreachable(get(map_id).code_map, offset=offset, limit=limit)

    @app.get("/api/maps/{map_id}/roadmap")
    def get_roadmap(map_id: str, all: bool = False) -> dict[str, Any]:
        return ops.roadmap_view(get(map_id).code_map, all_items=all)

    def scripts(loaded: _Loaded) -> script_selection.Selection:
        with switching:
            if loaded.scripts is None:
                loaded.scripts = script_selection.Selection.load(
                    loaded.code_map, notes, loaded.repo
                )
            return loaded.scripts

    def selected_store(choice: script_selection.Selection) -> InsightStore:
        return (
            script_selection.SelectedStore(notes, bool(choice.excluded)) if choice.items else notes
        )

    @app.get("/api/maps/{map_id}/course")
    def get_course(map_id: str) -> dict[str, Any]:
        loaded = get(map_id)
        out = ops.course_view(loaded.code_map)
        # 機能の名前は、設計読み役が書いたものがあれば使う（AI の印つき。Issue #145）
        insights_data = insight_view(loaded)
        names = insights_data["features"]
        for p in out["parts"]:
            got = names.get(p["id"])
            if got:
                p.update(name=got["name"], named_by="llm", summary=got["summary"])
                if (insights_data["overview"] or {}).get("previous"):
                    p["previous"] = True
        return out

    @app.get("/api/maps/{map_id}/course/{chapter_id}")
    def get_course_chapter(map_id: str, chapter_id: str) -> dict[str, Any]:
        loaded = get(map_id)
        read = reader(loaded)

        with switching:
            choice = scripts(loaded)
            key = repo_key(loaded.repo)
            fallback = None
            # 章ごとに一つの地図で照合する。異なる範囲のステップをつなぎ合わせない。
            for scope in chain([choice], choice.alternatives(loaded.code_map, notes, key)):
                m = scope.code_map
                if scope.empty:
                    continue
                try:
                    ch = course(m).chapter(chapter_id)
                except StopIteration:
                    continue
                view = ops.course_chapter_view(m, chapter_id, read, scopes)
                reading = incremental.Reading()
                data = saved_insights(loaded, scope, reading=reading)
                attached = narrator.attach(
                    view,
                    ch,
                    incremental.ChapterStore(
                        selected_store(scope), reading.context, reading=reading
                    ),
                    repo=key,
                    read=read,
                    scopes=scopes,
                    code_map=m,
                    feature_names={k: v["name"] for k, v in data["features"].items()},
                )
                if attached.get("ai"):
                    return attached
                fallback = view
            if fallback is not None:
                return fallback
            raise ApiError(404, "chapter_not_found", f"教科書に無い章：{chapter_id}")

    @app.get("/api/maps/{map_id}/features")
    def get_features(map_id: str) -> dict[str, Any]:
        return ops.features_view(get(map_id).code_map)

    @app.get("/api/maps/{map_id}/layers")
    def get_layers(map_id: str) -> dict[str, Any]:
        return ops.layers_view(get(map_id).code_map)

    files = LocalSourceFiles()

    @app.get("/api/maps/{map_id}/tree")
    def get_tree(map_id: str) -> dict[str, Any]:
        """本体のフォルダの木（ガイドの段 1）。"""
        return {"items": guide.tree(get(map_id).code_map)}

    @app.get("/api/maps/{map_id}/module")
    def get_module(map_id: str, id: str) -> dict[str, Any]:
        """モジュールの札：定義・呼ぶ先・呼ぶ元（ガイドの段 2）。"""
        try:
            return guide.module_card(get(map_id).code_map, id)
        except KeyError:
            raise ApiError(404, "module_not_found", f"モジュールが地図に無い：{id}") from None

    @app.get("/api/maps/{map_id}/files")
    def get_files(map_id: str) -> dict[str, Any]:
        """地図のファイル（エディターのファイルの木）。"""
        return {"items": code.files(get(map_id).code_map)}

    @app.get("/api/maps/{map_id}/outline")
    def get_outline(map_id: str, file: str) -> dict[str, Any]:
        """ファイルの定義と、行ごとの呼び出し（行き先つき）。"""
        try:
            return code.outline(get(map_id).code_map, file)
        except code.NotInMap:
            raise ApiError(404, "file_not_in_map", f"地図に無いファイル：{file}") from None

    @app.get("/api/maps/{map_id}/links")
    def get_links(map_id: str, node: str) -> dict[str, Any]:
        """点の呼ぶ元と呼ぶ先。"""
        try:
            return code.links(get(map_id).code_map, node)
        except KeyError:
            raise ApiError(404, "node_not_found", f"点が地図に無い：{node}") from None

    @app.get("/api/maps/{map_id}/impact")
    def get_impact(map_id: str, node: str) -> dict[str, Any]:
        """選択した関数の呼び元と影響しうる入口。"""
        try:
            return impact.impact(get(map_id).code_map, node)
        except KeyError:
            raise ApiError(404, "node_not_found", f"関数が地図に無い：{node}") from None

    scopes = TreeSitterScopeReader()

    @app.get("/api/maps/{map_id}/inside")
    def get_inside(map_id: str, node: str) -> dict[str, Any]:
        """関数・クラスの中身：引数・中の変数・メソッド・属性（Issue #131、ADR 0048）。"""
        loaded = get(map_id)
        try:
            return code.inside(
                loaded.code_map, node, lambda rel: files.read_text(loaded.root, rel), scopes
            )
        except KeyError:
            raise ApiError(404, "node_not_found", f"関数かクラスが地図に無い：{node}") from None
        except OSError:
            raise ApiError(404, "file_not_in_map", "ソースを読めませんでした") from None

    @app.get("/api/maps/{map_id}/unresolved")
    def get_unresolved(
        map_id: str, offset: int = 0, limit: int = ops.DEFAULT_LIMIT
    ) -> dict[str, Any]:
        """結べない呼び出しと、その理由。"""
        return code.unresolved(get(map_id).code_map, offset=offset, limit=limit)

    @app.get("/api/maps/{map_id}/layer-graph")
    def get_layer_graph(map_id: str) -> dict[str, Any]:
        """層どうしのつながりと向き（アーキテクチャの図）。"""
        return code.layer_graph(get(map_id).code_map)

    @app.post("/api/maps/{map_id}/reflexion")
    def post_reflexion(map_id: str, req: ReflexionRequest) -> dict[str, Any]:
        """推測した構造（まとまりと使う向き）を、実際の依存と比べる（ガイドの段 1）。"""
        code_map = get(map_id).code_map
        groups = {g.name: g.places for g in req.groups}
        try:
            return guide.reflexion(code_map, groups, [(a.src, a.dst) for a in req.arrows])
        except ValueError as exc:
            raise ApiError(400, "invalid_groups", str(exc)) from None

    @app.get("/api/maps/{map_id}/source")
    def get_source(
        map_id: str, file: str, start: int = 1, end: int | None = None
    ) -> dict[str, Any]:
        """地図にあるファイルの行。画面に見せるだけで、LLM には送らない。"""
        loaded = get(map_id)
        try:
            return guide.source_lines(
                loaded.code_map, loaded.root, files, file, start=start, end=end
            )
        except (guide.NotInMap, OSError):
            raise ApiError(404, "file_not_in_map", f"地図に無いファイル：{file}") from None

    def reader(loaded: _Loaded) -> Reader:
        return lambda rel: files.read_text(loaded.root, rel)

    def insight_model_id() -> str:
        if provider == "codex":
            from tansaku.adapters.llm.codex import MODEL
        else:
            from tansaku.adapters.llm.agent_sdk import MODEL
        return f"{provider}:{MODEL}"

    def start_insights(loaded: _Loaded, *, force: bool = False) -> None:
        key = repo_key(loaded.repo)
        choice = scripts(loaded)
        if choice.empty:
            return
        use_codex = provider == "codex"

        async def work(progress: Any, steps: Any) -> None:
            nonlocal force
            if choice.items and (maps.get(loaded.id) is not loaded or loaded.scripts is not choice):
                return
            # 自動再開は同じ世代の未完了分だけを頼む。
            regenerate, force = force, False
            if use_codex:
                # ジョブ専用の asyncio.run が終了時に回収する。Pool の後ろで再び待たせない。
                asyncio.get_running_loop().set_default_executor(
                    ThreadPoolExecutor(max_workers=START)
                )
            await insights.build(
                choice.code_map,
                codex_model() if use_codex else architect_model or _default_architect(),
                selected_store(choice),
                None if use_codex else secrets,
                repo=key,
                read=reader(loaded),
                model_id=insight_model_id(),
                files=loaded.files,
                force=regenerate,
                on_progress=progress,
                pressure=memory_pressure.reader(),
                on_steps=steps,
                scopes=scopes,
            )
            choice.remember_partial(notes, key)

        jobs.start(loaded.id, work)

    def saved_insights(
        loaded: _Loaded,
        choice: script_selection.Selection,
        *,
        reading: incremental.Reading | None = None,
        job: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """範囲ごとに保存分を照合する。進捗を数えるのは次の生成範囲だけ。"""
        return insights.view(
            choice.code_map,
            selected_store(choice),
            repo=repo_key(loaded.repo),
            read=reader(loaded),
            model_id=insight_model_id(),
            files=loaded.files,
            reading=reading,
            legacy_full_map=loaded.legacy_map and not choice.excluded,
            count_chapters=job is not None,
            status=job.get("status") if job else None,
            error=job.get("error") if job else None,
            steps=job.get("steps") if job else None,
            scopes=scopes,
        )

    def insight_view(loaded: _Loaded) -> dict[str, Any]:
        with switching:
            st = jobs.state.get(loaded.id, {}).copy()
            choice = scripts(loaded)
            v = saved_insights(loaded, choice, job=st)
            if choice.items and v["consent"] is not None:
                for scope in choice.alternatives(loaded.code_map, notes, repo_key(loaded.repo)):
                    other = saved_insights(loaded, scope)
                    v["modules"] = other["modules"] | v["modules"]
                    if not v["overview"]:
                        v["overview"] = other["overview"]
                        v["features"] = other["features"]
                v["previous"] = bool((v["overview"] or {}).get("previous")) or any(
                    m.get("previous") for m in v["modules"].values()
                )
            if st and st["status"] == "running" and st["total"]:
                v["progress"] = {"done": st["done"], "total": st["total"]}
            if st.get("status") == "failed":
                for field in ("failed_step", "error_code", "retryable"):
                    v[field] = st.get(field)
            if choice.items:
                v["scripts"] = choice.view(loaded.code_map)
                if choice.empty:
                    v.update(
                        status="idle",
                        chapters={"done": 0, "total": 0},
                        progress={"done": 0, "total": 0},
                    )
            v["provider"] = provider
            return v

    @app.get("/api/maps/{map_id}/insights")
    def get_insights(map_id: str) -> dict[str, Any]:
        """裏のエージェントが作った解説（AI の印つき）と、作る仕事の状態（ADR 0044）。"""
        return insight_view(get(map_id))

    @app.put("/api/maps/{map_id}/insights/scripts")
    def put_scripts(map_id: str, req: ScriptRequest, preview: bool = False) -> dict[str, Any]:
        loaded = get(map_id)
        with switching:
            require_provider(req.provider)
            items = scripts(loaded).items
            excluded = set(req.excluded)
            if not items or excluded - items.keys():
                raise ApiError(409, "scripts_changed", "生成対象を確認し直してください")
            choice = script_selection.Selection(
                items, excluded, script_selection.select(loaded.code_map, excluded)
            )
            if preview:
                return choice.view(loaded.code_map)
            with jobs.lock:
                if jobs.running(map_id):
                    raise ApiError(409, "llm_busy", "解説の完了を待ってください")
                jobs.cancel_resume(map_id)
                jobs.state.pop(map_id, None)
                choice.save(notes, loaded.repo)
                loaded.scripts = choice
            return insight_view(loaded)

    @app.put("/api/maps/{map_id}/insights/consent")
    def put_consent(map_id: str, req: ConsentRequest) -> dict[str, Any]:
        """このリポジトリのソースを LLM に送るかを決める。決めたら作り始める（認証があれば）。"""
        loaded = get(map_id)
        with switching:
            require_provider(req.provider)
            if jobs.running(map_id):
                raise ApiError(409, "llm_busy", "解説の完了を待ってください")
            notes.set_consent(repo_key(loaded.repo), req.allow)
            if status()["configured"]:
                start_insights(loaded)
            return insight_view(loaded)

    @app.post("/api/maps/{map_id}/insights")
    def post_insights(
        map_id: str, provider: Provider = "claude", force: bool = False
    ) -> dict[str, Any]:
        loaded = get(map_id)
        with switching:
            require_provider(provider)
            if notes.consent(repo_key(loaded.repo)) is None:
                raise ApiError(409, "consent_required", "ソースを LLM に送るかを先に決めてください")
            if not status()["configured"]:
                raise ApiError(409, "no_credential", "設定で送信先の認証を確認してください")
            choice = scripts(loaded)
            if choice.empty:
                raise ApiError(409, "scripts_required", "生成対象を選んでください")
            if force and jobs.running(map_id):
                raise ApiError(409, "llm_busy", "解説の完了を待ってください")
            start_insights(loaded, force=force)
            return insight_view(loaded)

    def comparison(map_id: str) -> tuple[_Loaded, Readings | None]:
        loaded = get(map_id)
        if cache_dir is None:
            return loaded, None
        try:
            with locked(publication_lock(map_id)), closing(with_store(cache_dir)) as store:
                rec = store.record(map_id)
                pair = store.readings(map_id)
                if (
                    not rec
                    or rec.root != str(loaded.root)
                    or (
                        pair
                        and (pair.repo != loaded.repo or pair.current.fingerprint != rec.key.commit)
                    )
                ):
                    raise ApiError(409, "map_changed", "地図を開き直してください")
                return loaded, pair
        except StoreBusy:
            raise ApiError(503, "cache_busy", "比較を読み込めません") from None

    @app.get("/api/maps/{map_id}/reading-changes")
    def get_changes(map_id: str) -> dict[str, Any]:
        loaded, pair = comparison(map_id)
        view = reading_changes.summary(pair, loaded.code_map)
        with switching:
            return {**view, "provider": provider, "consent": notes.consent(repo_key(loaded.repo))}

    def checked_pair(map_id: str, req: ChangeRequest) -> tuple[_Loaded, Readings]:
        loaded, pair = comparison(map_id)
        if (
            pair is None
            or req.previous.model_dump() != reading_changes.version(pair.previous)
            or req.current.model_dump() != reading_changes.version(pair.current)
        ):
            raise ApiError(409, "map_changed", "比較する版を確認してください")
        return loaded, pair

    def git_diff(loaded: _Loaded, pair: Readings, file: str) -> verified_diff.Diff:
        kind = (pair.changes() or {}).get(file)
        if (
            kind not in ("added", "modified", "deleted")
            or not file.endswith((".py", ".ts", ".tsx", ".go", ".rs"))
            or (kind != "deleted" and not any(n.path == file for n in loaded.code_map.nodes))
        ):
            raise ApiError(422, "invalid_file", "変更対象のコードを選んでください")
        before, after = verified_sources(work_dir, loaded.origin, pair, file)
        return verified_diff.build(file, before, after)

    @app.post("/api/maps/{map_id}/reading-changes/preview")
    def preview_change(map_id: str, req: ChangeRequest) -> dict[str, Any]:
        loaded, pair = checked_pair(map_id, req)
        try:
            diff = git_diff(loaded, pair, req.file)
        except FingerprintMismatch:
            return {"verified": False, "reason": "mismatch"}
        except ValueError:
            return {"verified": False, "reason": "unavailable"}
        with switching:
            require_provider(req.provider)
            if maps.get(map_id) is not loaded:
                raise ApiError(409, "map_changed", "地図を開き直してください")
        return {
            "verified": True,
            "before": [asdict(r) for r in diff.before],
            "after": [asdict(r) for r in diff.after],
            "truncated": diff.truncated,
            "token": req.preview_token(map_id, diff),
        }

    @app.post("/api/maps/{map_id}/reading-changes")
    async def explain_change(map_id: str, req: ExplanationRequest) -> dict[str, Any]:
        nonlocal chats
        loaded, pair = await asyncio.to_thread(checked_pair, map_id, req)
        with switching:
            require_provider(req.provider)
            if notes.consent(repo_key(loaded.repo)) is not True:
                raise ApiError(409, "consent_required", "本文の送信許可が必要です")
            chats += 1
        try:
            use_codex = req.provider == "codex"
            if use_codex and not (await asyncio.to_thread(status))["configured"]:
                raise cred.NoCredential
            env = {} if use_codex else cred.sdk_env(secrets)
            evidence: reading_changes.Evidence | verified_diff.Diff
            if req.preview is not None:
                evidence = await asyncio.to_thread(git_diff, loaded, pair, req.file)
                if req.preview != req.preview_token(map_id, evidence) or (
                    evidence.before and not req.allow_previous
                ):
                    raise ApiError(409, "consent_required", "前回の送信範囲を確認してください")
                system, schema = verified_diff.SYSTEM, verified_diff.SCHEMA
            else:
                evidence = await asyncio.to_thread(
                    reading_changes.material, pair, loaded.code_map, req.file, reader(loaded)
                )
                system, schema = reading_changes.SYSTEM, reading_changes.SCHEMA
            with switching:
                if maps.get(map_id) is not loaded:
                    raise ApiError(409, "map_changed", "地図を開き直してください")
                if notes.consent(repo_key(loaded.repo)) is not True:
                    raise ApiError(409, "consent_required", "本文の送信許可が必要です")
            model = codex_model() if use_codex else architect_model or _default_architect()
            result = await model.run(
                system=system,
                prompt=evidence.prompt,
                tools=[],
                env=env,
                schema=schema,
                max_turns=3,
            )
            if maps.get(map_id) is not loaded:
                raise ApiError(409, "map_changed", "地図を開き直してください")
            return evidence.verify(result)
        except cred.NoCredential:
            raise ApiError(409, "no_credential", "設定で認証を確認してください") from None
        except (OSError, ValueError):
            raise ApiError(422, "insufficient_evidence", "根拠を確認できません") from None
        except LlmFailed:
            raise ApiError(502, "llm_failed", "解説できませんでした") from None
        finally:
            with switching:
                chats -= 1

    @app.post("/api/maps/{map_id}/chat")
    async def post_chat(map_id: str, req: ChatRequest) -> dict[str, Any]:
        nonlocal chats
        loaded = get(map_id)
        with switching:
            require_provider(req.provider)
            read = reader(loaded) if notes.consent(repo_key(loaded.repo)) is True else None
            chats += 1
        try:
            use_codex = req.provider == "codex"
            if use_codex and not (await asyncio.to_thread(status))["configured"]:
                raise cred.NoCredential("設定で Codex の ChatGPT ログインを確認してください")
            return await chat.ask(
                loaded.code_map,
                codex_model() if use_codex else chat_model or _default_chat(),
                None if use_codex else secrets,
                req.question,
                context=dict(req.context),
                history=[t.model_dump() for t in req.history],
                read=read,
            )
        except cred.NoCredential as exc:
            raise ApiError(409, "no_credential", str(exc)) from None
        except LlmFailed as exc:
            raise ApiError(502, "llm_failed", str(exc)) from None
        except ValueError as exc:
            raise ApiError(400, "invalid_request", str(exc)) from None

        finally:
            with switching:
                chats -= 1

    @app.post("/api/settings/codex/login")
    def login_codex() -> dict[str, Any]:
        from tansaku.adapters.llm.codex import status as codex_status

        nonlocal logging_in
        with switching:
            require_provider("codex")
            if logging_in or chats or jobs.busy():
                raise ApiError(409, "llm_busy", "ログイン・チャット・解説の完了を待ってください")
            logging_in = True
        try:
            return codex_status(codex_home, login=True)
        finally:
            with switching:
                logging_in = False

    @app.get("/api/settings/llm")
    def get_llm() -> dict[str, Any]:
        with switching:
            return status()

    @app.put("/api/settings/llm")
    def put_llm(req: LlmRequest) -> dict[str, Any]:
        try:
            with switching:
                require_provider("claude")
                return cred.save(secrets, req.kind, req.value)
        except cred.InvalidCredential as exc:
            raise ApiError(400, "invalid_credential", str(exc)) from None

    @app.delete("/api/settings/llm")
    def delete_llm() -> dict[str, Any]:
        with switching:
            require_provider("claude")
            return cred.clear(secrets)

    memory_progress = MemoryGraphStore()  # 置き場を持たないときだけ使う

    def progress_call(map_id: str, fn: Any) -> dict[str, Any]:
        get(map_id)  # 無い地図は 404
        try:
            if cache_dir is None:
                return dict(fn(memory_progress))
            store = with_store(cache_dir)
            try:
                return dict(fn(store))
            finally:
                store.close()
        except prog.ProgressTooLarge as exc:
            raise ApiError(413, "progress_too_large", str(exc)) from None
        except prog.InvalidProgress as exc:
            raise ApiError(400, "invalid_request", str(exc)) from None
        except StoreBusy as exc:
            raise ApiError(503, "cache_busy", str(exc)) from None

    @app.get("/api/maps/{map_id}/progress")
    def get_progress(map_id: str) -> dict[str, Any]:
        """地図ごとの学んだ記録（Issue #112）。サーバーの裏の DuckDB に残す。"""
        return progress_call(map_id, lambda s: prog.read(s, map_id))

    @app.put("/api/maps/{map_id}/progress/{key}")
    def put_progress(map_id: str, key: str, req: ProgressRequest) -> dict[str, Any]:
        return progress_call(map_id, lambda s: prog.save(s, map_id, key, req.value))

    @app.delete("/api/maps/{map_id}/progress/{key}")
    def delete_progress(map_id: str, key: str) -> dict[str, Any]:
        return progress_call(map_id, lambda s: prog.delete(s, map_id, key))

    @app.get("/api/settings/git")
    def get_git() -> dict[str, Any]:
        return cred.git_status(secrets)

    @app.put("/api/settings/git")
    def put_git(req: GitTokenRequest) -> dict[str, Any]:
        try:
            return cred.git_save(secrets, req.host, req.value)
        except cred.InvalidCredential as exc:
            raise ApiError(400, "invalid_credential", str(exc)) from None

    @app.delete("/api/settings/git/{host}")
    def delete_git(host: str) -> dict[str, Any]:
        return cred.git_clear(secrets, host)

    if static_dir is not None and static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="web")

    return app
