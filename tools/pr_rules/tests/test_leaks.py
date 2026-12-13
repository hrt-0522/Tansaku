"""秘密の値と個人のメールアドレスの検査（ADR 0029）。

本物に見える値をテストのファイルに書くと、この検査そのものに引っかかるので、つなげて作る。
"""

from pr_rules.leaks import Commit, bad_commit_emails, find_leaks

AT = "@"


def test_noreply_のメールは通す():
    commits = [
        Commit("a1", "1+someone" + AT + "users.noreply.github.com", "noreply" + AT + "github.com"),
        Commit("b2", "noreply" + AT + "anthropic.com", "noreply" + AT + "anthropic.com"),
    ]
    assert bad_commit_emails(commits) == []


def test_個人のメールのコミットは落とす_値は出さない():
    personal = "taro" + AT + "mail.example-isp.jp"
    errors = bad_commit_emails([Commit("abcdef123456", personal, "noreply" + AT + "github.com")])
    assert len(errors) == 1
    assert "abcdef1" in errors[0] and "作者" in errors[0]
    assert personal not in errors[0]


def patch(*added: str) -> str:
    return "@@ -1,1 +1,3 @@\n context\n" + "".join(f"+{a}\n" for a in added)


def test_足した行の秘密の値を見つける_値は出さない():
    token = "ghp_" + "A1b2C3d4" * 5
    found = find_leaks({"src/a.py": patch("x = 1", f'TOKEN = "{token}"')})
    assert [(f.path, f.line, f.kind) for f in found] == [("src/a.py", 3, "GitHub のトークン")]
    assert token not in str(found)


def test_いろいろな秘密の形():
    lines = [
        "sk-ant-" + "api03-" + "x" * 40,
        "AKIA" + "ABCDEFGHIJKLMNOP",
        "-----BEGIN " + "RSA PRIVATE KEY-----",
        "github_pat_" + "1" * 30,
        "xoxb-" + "123456789012-abcdef",
    ]
    kinds = [f.kind for f in find_leaks({"a.txt": patch(*lines)})]
    assert kinds == [
        "Anthropic の API キー",
        "AWS のアクセスキー",
        "秘密鍵",
        "GitHub のトークン",
        "Slack のトークン",
    ]


def test_許した形でないメールアドレスを見つける():
    ok = [
        "77101897+hrt-0522" + AT + "users.noreply.github.com",
        "user" + AT + "example.com",
        "git" + AT + "github.com:owner/repo.git",
        "Co-Authored-By: Claude <noreply" + AT + "anthropic.com>",
    ]
    bad = "hanako" + AT + "gmail.com"
    found = find_leaks({"docs/a.md": patch(*ok, f"連絡先：{bad}")})
    assert [(f.line, f.kind) for f in found] == [(6, "個人のメールアドレス")]
    assert bad not in str(found)


def test_消した行と元からある行は見ない():
    bad = "hanako" + AT + "gmail.com"
    text = f"@@ -1,2 +1,1 @@\n {bad}\n-{bad}\n+ok\n"
    assert find_leaks({"a.md": text}) == []


def test_行の番号はハンクの頭から数える():
    text = "@@ -10,2 +20,3 @@\n a\n-b\n+c\n+" + "AKIA" + "ABCDEFGHIJKLMNOP\n"
    assert [f.line for f in find_leaks({"a.py": text})] == [22]
