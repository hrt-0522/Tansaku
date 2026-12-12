from .models import Repo, User


def all_repos() -> list[Repo]:
    return []


def loop(users: list[User]):
    for u in users:
        u.display()
    return [r.get(1) for r in all_repos()]


def build(repo: Repo | None = None, repos: list[Repo] | None = None):
    repo = repo or Repo()
    repo.get(1)
    repos = repos if repos is not None else []
    for r in repos:
        r.get(2)
