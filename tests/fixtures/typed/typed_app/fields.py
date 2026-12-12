from dataclasses import dataclass

from .models import Repo, User


@dataclass
class Ctx:
    repo: Repo
    name: str = "x"


def use(c: Ctx):
    c.repo.get(1)
    c.name.upper()


class Holder:
    def __init__(self, raw):
        self.user: User = raw

    def show(self):
        return self.user.display()
