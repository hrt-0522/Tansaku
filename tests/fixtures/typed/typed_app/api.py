from fastapi import APIRouter

from .deps import RepoDep
from .models import Repo, User

router = APIRouter()


@router.get("/users/{uid}")
def read_user(uid: int, repo: RepoDep):
    user = repo.get(uid)
    return user.display()


def helper(repo: Repo | None = None, u: User | None = None):
    repo.get(1)
    u.display()


def ctx():
    with Repo() as r:
        r.get(2)


def lits():
    xs = []
    xs.append(1)
    s = "a"
    s.upper()
    d = {}
    d.get("k")
    n = [x for x in xs]
    n.sort()
