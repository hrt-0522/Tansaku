"""道具を組み立てる場所（composition root）。中心は道具を知らないので、ここで選んで渡す。"""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Callable, Mapping
from contextlib import nullcontext
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from tansaku.adapters.frameworks.builtin import (
    AlembicAdapter,
    CliAdapter,
    FastAPIAdapter,
    LibraryAdapter,
    ProjectScriptsAdapter,
    PydanticAdapter,
    PytestAdapter,
    ScriptAdapter,
)
from tansaku.adapters.parsing.repository import RepositoryParser
from tansaku.adapters.source.git import GitRemoteSource
from tansaku.adapters.source.local import LocalCopySource, LocalSnapshot
from tansaku.adapters.source.workspace import Lease, locked, retire
from tansaku.adapters.store.duckdb_store import DuckDbGraphStore
from tansaku.application.ports import (
    FrameworkAdapter,
    RepositorySource,
    SourceRecord,
    Workspace,
)
from tansaku.application.usecases.indexing import index_cached, index_repository, index_with_key
from tansaku.domain.intake import GitSpec, Spec
from tansaku.domain.map import CodeMap


def default_frameworks(root: Path) -> list[FrameworkAdapter]:
    """既定のフレームワークのアダプターの組（ADR 0009）。"""
    return [
        FastAPIAdapter(),
        ScriptAdapter(),
        PytestAdapter(),
        AlembicAdapter(),
        PydanticAdapter(),
        LibraryAdapter(),
        CliAdapter(),
        ProjectScriptsAdapter(root),
    ]


def index(root: Path, cache_dir: Path | None = None) -> CodeMap:
    """既定の道具で、手元のフォルダの地図を作る。

    cache_dir を渡すと、そこの maps.duckdb に地図を残し、同じ中身なら使い回す（ADR 0026）。
    """
    frameworks = default_frameworks(root)
    if cache_dir is None:
        return index_repository(root, RepositoryParser(), frameworks)
    cache_dir.mkdir(parents=True, exist_ok=True)
    store = DuckDbGraphStore(cache_dir / "maps.duckdb")
    try:
        return index_cached(root, RepositoryParser(), frameworks, store, LocalSnapshot())
    finally:
        store.close()


def workspaces_dir(cache_dir: Path | None) -> Path:
    """ワークスペースの置き場：地図の置き場の workspaces/。残さないときは一時フォルダ。"""
    if cache_dir is None:
        return Path(tempfile.mkdtemp(prefix="tansaku-ws-"))
    return cache_dir / "workspaces"


def open_source(
    spec: Spec,
    work_dir: Path,
    token_for: Callable[[str], str | None] | None = None,
    remote: RepositorySource | None = None,
) -> Workspace:
    """取り込み元から、Tansaku が持つワークスペースを用意する（ADR 0041）。"""
    if isinstance(spec, GitSpec):
        return (remote or GitRemoteSource(work_dir, token_for=token_for)).prepare(spec)
    return LocalCopySource(work_dir).prepare(spec)


def index_workspace(ws: Workspace, cache_dir: Path | None = None) -> CodeMap:
    """ワークスペースの地図を作る。鍵のリポジトリは出どころ（URL か元のパス）にする。"""
    frameworks = default_frameworks(ws.root)
    if cache_dir is None:
        return index_repository(ws.root, RepositoryParser(), frameworks)
    cache_dir.mkdir(parents=True, exist_ok=True)
    store = DuckDbGraphStore(cache_dir / "maps.duckdb")
    try:
        return index_cached(
            ws.root, RepositoryParser(), frameworks, store, LocalSnapshot(), ws.repo
        )
    finally:
        store.close()


# --- データの置き場（ADR 0043）---

DATA_ENV = "TANSAKU_DATA_DIR"
LEGACY_ENV = "TANSAKU_CACHE_DIR"  # 前の名前。当面受ける


def checkout_root() -> Path | None:
    """ソース（git のクローン）から動かしているなら、その根。入れたもの（wheel）なら None。"""
    root = Path(__file__).resolve().parents[3]
    if (root / "pyproject.toml").is_file() and (root / ".git").exists():
        return root
    return None


def resolve_data_dir(
    explicit: str | None, env: Mapping[str, str], checkout: Path | None, home: Path
) -> Path:
    """データの置き場：引数 → TANSAKU_DATA_DIR → TANSAKU_CACHE_DIR → リポジトリの data/ →
    ~/.local/share/tansaku/data。"""
    for v in (explicit, env.get(DATA_ENV), env.get(LEGACY_ENV)):
        if v:
            return Path(v).expanduser()
    if checkout is not None:
        return checkout / "data"
    return home / ".local" / "share" / "tansaku" / "data"


def legacy_dir(home: Path | None = None) -> Path:
    return (home or Path.home()) / ".cache" / "tansaku"


def migrate_legacy(old: Path, new: Path) -> list[str]:
    """前の置き場（~/.cache/tansaku）の地図とワークスペースを、新しい置き場に移す。

    新しい置き場に同じ名前のものがあれば、そのものは移さない（上書きしない）。移した名前を返す。
    """
    if not old.is_dir() or old.resolve() == new.resolve():
        return []
    moved: list[str] = []
    for name in ("maps.duckdb", "maps.duckdb.wal", "workspaces"):
        src, dst = old / name, new / name
        if src.exists() and not dst.exists():
            new.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            moved.append(name)
    return [m for m in moved if not m.endswith(".wal")]


def data_dir(explicit: str | None = None) -> Path:
    """データの置き場を決め、前の置き場に残っていれば移す。"""
    d = resolve_data_dir(explicit, os.environ, checkout_root(), Path.home())
    migrate_legacy(legacy_dir(), d)
    return d


def _store(data: Path) -> DuckDbGraphStore:
    data.mkdir(parents=True, exist_ok=True)
    return DuckDbGraphStore(data / "maps.duckdb")


def index_and_remember(
    ws: Workspace,
    data: Path | None,
    record_id: str,
    summarize: Callable[[CodeMap], dict[str, Any]],
) -> tuple[CodeMap, SourceRecord | None]:
    """ワークスペースの地図を作り（同じ中身なら使い回し）、開いた地図の記録も残す。"""
    frameworks = default_frameworks(ws.root)
    if data is None:
        return index_repository(ws.root, RepositoryParser(), frameworks), None
    store = _store(data)
    try:
        files: dict[str, str] = {}
        code_map, key = index_with_key(
            ws.root, RepositoryParser(), frameworks, store, LocalSnapshot(files), ws.repo
        )
        rec = SourceRecord(
            id=record_id,
            root=str(ws.root),
            origin=ws.origin,
            key=key,
            summary=summarize(code_map),
            files=files,
            updated_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        )
        previous = store.record(record_id)
        with ws.lease.saving() if isinstance(ws.lease, Lease) else nullcontext():
            store.remember(rec, files)
        if previous is not None and previous.root != rec.root:
            retire(workspaces_dir(data), Path(previous.root))
        return code_map, rec
    finally:
        store.close()


def forget_record(data: Path, record_id: str) -> tuple[SourceRecord | None, list[SourceRecord]]:
    """置き場から記録とその地図・学んだ記録を消す（Issue #190）。（消した記録・残った記録）。"""
    if not (data / "maps.duckdb").exists():
        return None, []
    store = _store(data)
    try:
        return store.forget(record_id), store.records()
    finally:
        store.close()


def remove_workspace(base: Path, root: Path, keep: list[Path]) -> bool:
    """Tansaku が持つコピー（base の下の 1 つの場所）を消す（Issue #190）。消したら True。

    base の外・base そのもの・リンク・keep のどれかを含む場所は消さない（元のフォルダを守る）。
    """
    abs_base = Path(os.path.abspath(base))
    try:
        rel = Path(os.path.abspath(root)).relative_to(abs_base)
    except ValueError:
        return False
    if not rel.parts:
        return False
    slot_dir = abs_base / rel.parts[0]
    if slot_dir.is_symlink() or not slot_dir.is_dir():
        return False
    if slot_dir.resolve().parent != abs_base.resolve():
        return False
    for k in keep:
        kk = Path(os.path.abspath(k))
        if kk == slot_dir or slot_dir in kk.parents:
            return False
    with locked(abs_base / f".{slot_dir.name}.lock"):
        if any(slot_dir.glob("gen-*")):  # 旧形式を消すときも、並行して準備中の世代を守る
            return False
        shutil.rmtree(slot_dir)
    return True


def list_records(data: Path | None) -> list[SourceRecord]:
    if data is None or not (data / "maps.duckdb").exists():
        return []
    store = _store(data)
    try:
        return store.records()
    finally:
        store.close()


def load_record(data: Path | None, record_id: str) -> tuple[SourceRecord, CodeMap] | None:
    """記録と、その地図を置き場から読む。どちらか無ければ None。"""
    if data is None or not (data / "maps.duckdb").exists():
        return None
    store = _store(data)
    try:
        rec = store.record(record_id)
        if rec is None:
            return None
        pair = store.readings(record_id)
        if pair and pair.repo == rec.key.repo and pair.current.fingerprint == rec.key.commit:
            rec = replace(rec, files=pair.current.files)
        code_map = store.load(rec.key)
        return (rec, code_map) if code_map is not None else None
    finally:
        store.close()


# --- 地図ごとの学んだ記録（Issue #112）---


def with_store(data: Path) -> DuckDbGraphStore:
    """データの置き場の DuckDB を開く。使い終えたら close する（ほかのプロセスとぶつけない）。"""
    return _store(data)
