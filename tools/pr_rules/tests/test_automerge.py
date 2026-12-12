from pr_rules.automerge import Check, decide

REQUIRED = ("pr-rules", "docs-freshness")  # 文書だけの PR の要るチェック


def c(name, status="completed", conclusion="success"):
    return Check(name=name, status=status, conclusion=conclusion)


def test_全部通っていればマージする():
    checks = [c("pr-rules"), c("docs-freshness"), c("projects")]
    assert decide(checks, REQUIRED, draft=False) == ("merge", "")


def test_文書だけの_PR_は_ci_が無くてもマージする():
    assert decide([c("pr-rules"), c("docs-freshness")], REQUIRED, draft=False)[0] == "merge"


def test_走っているチェックがあれば待つ():
    checks = [c("pr-rules"), c("docs-freshness"), c("projects", "in_progress", None)]
    assert decide(checks, REQUIRED, draft=False)[0] == "wait"


def test_決まりのチェックがまだ無ければ待つ():
    assert decide([c("projects")], REQUIRED, draft=False)[0] == "wait"


def test_落ちたチェックがあればマージしない():
    checks = [c("pr-rules"), c("docs-freshness"), c("projects", conclusion="failure")]
    action, reason = decide(checks, REQUIRED, draft=False)
    assert action == "skip" and "projects" in reason


def test_飛ばしたチェックと中立は通ったとみなす():
    checks = [
        c("pr-rules"),
        c("docs-freshness"),
        c("x", conclusion="skipped"),
        c("y", conclusion="neutral"),
    ]
    assert decide(checks, REQUIRED, draft=False)[0] == "merge"


def test_下書きはマージしない():
    checks = [c("pr-rules"), c("docs-freshness")]
    assert decide(checks, REQUIRED, draft=True)[0] == "skip"


def test_自動マージ自身のチェックは数えない():
    checks = [c("pr-rules"), c("docs-freshness"), c("automerge", "in_progress", None)]
    assert decide(checks, REQUIRED, draft=False, ignore=("automerge",))[0] == "merge"


def test_同じ名前が何度も走ったら新しい方で決める():
    # API は新しい順に返す。先に出た方を使う
    checks = [c("pr-rules"), c("pr-rules", conclusion="failure"), c("docs-freshness")]
    assert decide(checks, REQUIRED, draft=False)[0] == "merge"


def test_文書だけなら_ci_を待たない():
    from pr_rules.automerge import required_checks

    assert required_checks(["docs/a.md", "README.md"]) == ("pr-rules", "docs-freshness")


def test_コードを変えたら_ci_の_projects_も要る():
    from pr_rules.automerge import required_checks

    assert {"product", "projects"} <= set(required_checks(["docs/a.md", "tools/x/a.py"]))
