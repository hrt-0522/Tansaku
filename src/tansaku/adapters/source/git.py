"""Git の取り込み（ADR 0020・0041）。対象のリポジトリの中身も設定も動かさない。

- git は引数の配列で呼び、シェルを通さない。URL と ref の前に `--end-of-options` を置く
- ユーザーとシステムの git の設定を読まない。hook・fsmonitor・認証の助け・submodule を切る
- 取り込みは裸のリポジトリに浅く fetch するだけで、checkout しない（filter・LFS が動かない）。
  ファイルは ls-tree と cat-file で読み、除く決まりに通してからワークスペースに書く
- 鍵は http.extraheader として子のプロセスの環境（GIT_CONFIG_*）にだけ入れる。
  URL・コマンドの引数・.git/config・地図・ログには残さない
"""

from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path

from tansaku.adapters.source.workspace import (
    MAX_REPO_BYTES,
    MAX_TOTAL_BYTES,
    Item,
    Report,
    locked,
    slot,
    write_workspace,
)
from tansaku.application.ports import (
    FetchFailed,
    GitAuthFailed,
    GitUnavailable,
    Origin,
    RepoTooLarge,
    Workspace,
)
from tansaku.domain.intake import MAX_FILE_BYTES, GitSpec, Spec

FETCH_TIMEOUT = 600
_SAFE_CONFIG = [
    "core.hooksPath=" + os.devnull,
    "core.fsmonitor=false",
    "core.symlinks=false",
    "credential.helper=",
    "submodule.recurse=false",
    "fetch.recurseSubmodules=false",
    "gc.auto=0",
    "protocol.allow=never",
]
_KEEP_ENV = (
    "PATH",
    "HOME",
    "SSH_AUTH_SOCK",
    "TMPDIR",
    "SYSTEMROOT",
    # 社内のネットや手元の証明書を通すため（鍵は入らない）
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
    "NO_PROXY",
    "no_proxy",
    "GIT_SSL_CAINFO",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
)


def git_env(token: str | None = None, host: str = "") -> dict[str, str]:
    """git の子のプロセスの環境。鍵があれば、そのホストへの https にだけ付ける。"""
    env = {k: os.environ[k] for k in _KEEP_ENV if k in os.environ}
    env.update(
        {
            "LC_ALL": "C",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_ASKPASS": "echo",
            "SSH_ASKPASS": "echo",
            "GIT_LFS_SKIP_SMUDGE": "1",
            "GIT_SSH_COMMAND": "ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new",
        }
    )
    if token and host:
        basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        env.update(
            {
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": f"http.https://{host}/.extraheader",
                "GIT_CONFIG_VALUE_0": f"Authorization: Basic {basic}",
            }
        )
    return env


def _config_args(protocols: tuple[str, ...]) -> list[str]:
    args: list[str] = []
    for c in [*_SAFE_CONFIG, *(f"protocol.{p}.allow=always" for p in protocols)]:
        args += ["-c", c]
    return args


_SCRUB = re.compile(r"(https?://)[^/@\s]*@|(Authorization:\s*\S+\s+)\S+", re.IGNORECASE)


def scrub(text: str) -> str:
    """誤りの文から、URL の利用者の部分と認証のヘッダーを伏せる。"""
    return _SCRUB.sub(lambda m: (m.group(1) or m.group(2) or "") + "***", text)


class GitRunner:
    """安全な既定で git を呼ぶ。"""

    def __init__(
        self,
        protocols: tuple[str, ...] = ("https", "ssh"),
        env: dict[str, str] | None = None,
    ) -> None:
        if shutil.which("git") is None:
            raise GitUnavailable("git のコマンドが見つかりません。git を入れてください")
        self.protocols = protocols
        self.env = env or git_env()

    def cmd(self, cwd: Path, *args: str) -> list[str]:
        return ["git", *_config_args(self.protocols), "-C", str(cwd), *args]

    def run(self, cwd: Path, *args: str, timeout: float = 120) -> str:
        try:
            out = subprocess.run(
                self.cmd(cwd, *args),
                env=self.env,
                capture_output=True,
                check=False,
                timeout=timeout,
                stdin=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired:
            raise FetchFailed(f"git が {int(timeout)} 秒で終わりませんでした") from None
        if out.returncode != 0:
            raise _classify(out.stderr.decode(errors="replace"))
        return out.stdout.decode(errors="surrogateescape")


def _classify(stderr: str) -> FetchFailed:
    low = stderr.lower()
    if any(
        w in low
        for w in (
            "authentication failed",
            "could not read username",
            "terminal prompts disabled",
            "permission denied (publickey)",
            "repository not found",
            "access denied",
            "correct access rights",
            "403",
        )
    ):
        return GitAuthFailed(
            "リポジトリが見つからないか、鍵が要ります。非公開のリポジトリなら、"
            "設定の画面で Git の鍵（トークン）を入れてください"
        )
    if "couldn't find remote ref" in low or "not our ref" in low:
        return FetchFailed("ブランチ・タグ・コミットが見つかりません（コミットは 40 文字で）")
    lines = [ln for ln in stderr.strip().splitlines() if ln.strip()]
    fatal = [ln for ln in lines if ln.lower().startswith(("fatal:", "error:"))]
    pick = (fatal or lines)[:1]
    last = scrub(pick[0])[:300] if pick else "理由は分かりません"
    return FetchFailed(f"取り込めませんでした：{last}")


def _tree(runner: GitRunner, repo: Path, rev: str) -> Iterator[tuple[str, str, str, int, str]]:
    """（mode, type, sha, size, path）を返す。"""
    out = runner.run(repo, "ls-tree", "-r", "-z", "-l", "--full-tree", rev)
    for rec in out.split("\0"):
        if not rec:
            continue
        meta, path = rec.split("\t", 1)
        mode, typ, sha, size = meta.split()
        yield mode, typ, sha, (int(size) if size.isdigit() else 0), path


class _CatFile:
    """git cat-file --batch を 1 本立て、1 つずつ読む（パイプが詰まらない）。"""

    def __init__(self, runner: GitRunner, repo: Path) -> None:
        self.p = subprocess.Popen(
            runner.cmd(repo, "cat-file", "--batch"),
            env=runner.env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )

    def read(self, sha: str) -> bytes:
        assert self.p.stdin is not None and self.p.stdout is not None
        self.p.stdin.write(sha.encode() + b"\n")
        self.p.stdin.flush()
        header = self.p.stdout.readline().split()
        if len(header) < 3:
            raise FetchFailed("取り込んだ中身が読めませんでした")
        data = self.p.stdout.read(int(header[2]))
        self.p.stdout.read(1)
        return data

    def close(self) -> None:
        if self.p.stdin:
            self.p.stdin.close()
        self.p.wait(timeout=30)


class GitRemoteSource:
    """Git の URL から、置き場の裸のリポジトリに浅く fetch し、ワークスペースを書く。

    置き場の形：<base>/<key の指紋>/clone（裸のリポジトリ）と gen-<世代>/ws/<名前>/。
    """

    def __init__(
        self,
        base: Path,
        *,
        token_for: Callable[[str], str | None] | None = None,
        protocols: tuple[str, ...] = ("https", "ssh"),
        max_file_bytes: int = MAX_FILE_BYTES,
        max_repo_bytes: int = MAX_REPO_BYTES,
        max_total_bytes: int = MAX_TOTAL_BYTES,
    ) -> None:
        self.base = base
        self.token_for = token_for or (lambda _host: None)
        self.protocols = protocols
        self.max_file_bytes = max_file_bytes
        self.max_repo_bytes = max_repo_bytes
        self.max_total_bytes = max_total_bytes

    def prepare(self, spec: Spec) -> Workspace:
        if not isinstance(spec, GitSpec):
            raise TypeError("GitRemoteSource は Git の URL だけを受ける")
        token = self.token_for(spec.host) if spec.url.startswith("https://") else None
        runner = GitRunner(self.protocols, git_env(token, spec.host))
        home = self.base / slot("git:" + spec.key)
        with locked(self.base / f".{home.name}.lock"):
            clone = home / "clone"
            if home.is_symlink() or clone.is_symlink():
                raise PermissionError(clone)
            fresh = not (clone / "HEAD").exists()
            if fresh:
                _rm(clone)
                clone.mkdir(parents=True)
                runner.run(clone, "init", "-q", "--bare", "--template=")
            want = spec.ref or "HEAD"
            named = _looks_like_name(want)
            # 名前は手元の決まった ref に入れる。コミットはそのまま取る
            refspec = f"+{want}:refs/tansaku/fetched" if named else want
            runner.run(
                clone,
                "fetch",
                "-q",
                "--depth",
                "1",
                "--no-tags",
                "--no-recurse-submodules",
                "--end-of-options",
                spec.url,
                refspec,
                timeout=FETCH_TIMEOUT,
            )
            rev = "refs/tansaku/fetched" if named else want
            commit = runner.run(
                clone, "rev-parse", "--verify", "--end-of-options", rev + "^{commit}"
            ).strip()
            report = Report()
            cat = _CatFile(runner, clone)
            try:
                items = (
                    Item(
                        rel=path,
                        size=size,
                        read=partial(cat.read, sha),
                        symlink=mode == "120000",
                        submodule=typ == "commit",
                    )
                    for mode, typ, sha, size, path in _tree(runner, clone, commit)
                )
                root, lease = write_workspace(
                    home,
                    spec.name,
                    items,
                    report,
                    max_file_bytes=self.max_file_bytes,
                    max_repo_bytes=self.max_repo_bytes,
                    max_total_bytes=self.max_total_bytes,
                )
            except RepoTooLarge:
                if fresh:
                    _rm(clone)  # 今回作った取得用のキャッシュだけを戻す
                raise
            finally:
                cat.close()
            if _size(clone) > self.max_repo_bytes:
                _rm(clone)  # 次は取り直す（浅い fetch を重ねて膨らんだとき）
        return Workspace(
            root=root,
            lease=lease,
            repo="git:" + spec.key,
            origin=Origin(
                kind="git",
                source=spec.url,
                ref=spec.ref,
                commit=commit,
                excluded=report.excluded,
                samples=report.samples,
            ),
        )


def _looks_like_name(ref: str) -> bool:
    """コミットの 40 文字（か 64 文字）でなければ、ブランチ・タグ・HEAD の名前と見る。"""
    return not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", ref)


def _rm(p: Path) -> None:
    if p.exists():
        shutil.rmtree(p, ignore_errors=True)


def _size(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


__all__ = ["GitRemoteSource", "GitRunner", "RepoTooLarge", "git_env", "scrub"]
