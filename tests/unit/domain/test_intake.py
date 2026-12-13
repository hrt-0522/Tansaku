"""取り込みの決まり：どの文字列を受けるか、どのファイルを除くか（ADR 0020・0041）。"""

import pytest

from tansaku.domain.intake import (
    GitSpec,
    LocalSpec,
    SourceRejected,
    classify_source,
    exclusion_reason,
)


@pytest.mark.parametrize(
    ("text", "host", "key", "name"),
    [
        (
            "https://github.com/fastapi/fastapi",
            "github.com",
            "github.com/fastapi/fastapi",
            "fastapi",
        ),
        (
            "https://github.com/fastapi/fastapi.git",
            "github.com",
            "github.com/fastapi/fastapi",
            "fastapi",
        ),
        ("https://GitHub.com/a/b/", "github.com", "github.com/a/b", "b"),
        (
            "https://git.example.com:8443/team/repo.git",
            "git.example.com",
            "git.example.com:8443/team/repo",
            "repo",
        ),
        ("ssh://git@github.com/a/b.git", "github.com", "github.com/a/b", "b"),
        ("git@github.com:a/b.git", "github.com", "github.com/a/b", "b"),
    ],
)
def test_受ける_Git_の_URL(text: str, host: str, key: str, name: str) -> None:
    spec = classify_source(text)
    assert isinstance(spec, GitSpec)
    assert spec.host == host
    assert spec.key == key
    assert spec.name == name
    assert spec.url == text.strip()


@pytest.mark.parametrize(
    "text",
    [
        "http://github.com/a/b",  # 平文
        "file:///etc",
        "ext::sh -c touch% /tmp/pwned",
        "https://user:secret@example.com/a/b",  # 鍵を URL に埋めない
        "https://x@example.com/a/b",
        "https://-oProxyCommand=evil/a/b",
        "ssh://-oProxyCommand=evil/a",
        "git@-oProxyCommand=evil:a/b",
        "git@github.com:-a/b",
        "https://github.com/a/b c",
        "https://github.com/a/../b",
        "https://github.com/a/b\nc",
        "https://github.com",
        "https://github.com/",
        "ftp://github.com/a/b",
    ],
)
def test_受けない_URL(text: str) -> None:
    with pytest.raises(SourceRejected):
        classify_source(text)


def test_手元のフォルダ() -> None:
    spec = classify_source("~/work/app")
    assert isinstance(spec, LocalSpec)
    assert spec.path.endswith("work/app") and "~" not in spec.path


def test_手元のフォルダに_ref_は付けられない() -> None:
    with pytest.raises(SourceRejected):
        classify_source("/tmp/app", ref="main")


@pytest.mark.parametrize("ref", ["main", "v1.2.3", "feature/x-y", "a" * 40])
def test_受ける_ref(ref: str) -> None:
    spec = classify_source("https://github.com/a/b", ref=ref)
    assert isinstance(spec, GitSpec)
    assert spec.ref == ref


@pytest.mark.parametrize("ref", ["-upload-pack=evil", "a..b", "a b", "x@{1}", "a\nb", "a" * 300])
def test_受けない_ref(ref: str) -> None:
    with pytest.raises(SourceRejected):
        classify_source("https://github.com/a/b", ref=ref)


@pytest.mark.parametrize("ref", [None, "", "  "])
def test_空の_ref_は_None(ref: str | None) -> None:
    spec = classify_source("https://github.com/a/b", ref=ref)
    assert isinstance(spec, GitSpec) and spec.ref is None


def test_空の文字列は断る() -> None:
    with pytest.raises(SourceRejected):
        classify_source("   ")


@pytest.mark.parametrize(
    "path",
    [
        ".env",
        "app/.env",
        ".env.local",
        ".env.production",
        "deploy/server.pem",
        "certs/tls.key",
        "keys/id_rsa",
        "keys/id_ed25519.pub",
        ".ssh/config",
        ".aws/credentials",
        "home/.netrc",
        ".npmrc",
        ".pypirc",
        "gcp/credentials.json",
        "infra/terraform.tfstate",
        "infra/terraform.tfstate.backup",
        "store.p12",
        "app.keystore",
        "config/secrets.yaml",
        "config/secrets.yml",
        "config/secrets.json",
        "config/master.key",
    ],
)
def test_秘密らしいファイルは除く(path: str) -> None:
    assert exclusion_reason(path, size=10, symlink=False, head=b"x") == "secret"


@pytest.mark.parametrize(
    "path",
    [
        ".env.example",
        ".env.sample",
        ".env.template",
        "app/main.py",
        "keys.py",
        "secret_sauce.py",
        "pyproject.toml",
    ],
)
def test_ふつうのファイルは残す(path: str) -> None:
    assert exclusion_reason(path, size=10, symlink=False, head=b"print(1)\n") is None


def test_大きすぎるファイルは除く() -> None:
    assert (
        exclusion_reason("a.py", size=10, symlink=False, head=b"x", max_file_bytes=5) == "too_large"
    )


def test_バイナリは除く() -> None:
    assert exclusion_reason("a.bin", size=10, symlink=False, head=b"ab\0cd") == "binary"


def test_リンクは除く() -> None:
    assert exclusion_reason("a.py", size=10, symlink=True, head=b"") == "symlink"


def test_秘密が先に決まる() -> None:
    assert exclusion_reason(".env", size=10**12, symlink=True, head=b"\0") == "secret"
