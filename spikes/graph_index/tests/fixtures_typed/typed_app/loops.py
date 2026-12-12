from .models import Repo, User


def all_repos() -> list[Repo]:
    return []


def loop(users: list[User]):
    for u in users:
        u.display()
    return [r.get(1) for r in all_repos()]
