from typing import Protocol


class Store(Protocol):
    def load(self): ...

    def save(self, x): ...


class MemStore:
    def load(self):
        return 1

    def save(self, x):
        return x


class HalfStore:
    def load(self):
        return 2


class Base:
    def run(self):
        return self.step()

    def step(self):
        return 0


class Fast(Base):
    def step(self):
        return 1


class Middleware:
    def __init__(self, app):
        self.app = app

    def __call__(self):
        return 1


def use(store: Store, b: Base):
    store.load()
    b.run()


def wire(app):
    app.add_middleware(Middleware)


class Faster(Fast):
    def step(self):
        return super().step()
