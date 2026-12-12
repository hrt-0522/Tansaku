from starlette.applications import Starlette


class Router:
    def put(self):
        return 1


class Base:
    def __init__(self):
        self.x = 1

    def hello(self):
        return 1


class App(Starlette):
    def __init__(self):
        super().__init__()
        self.router = Router()

    def go(self):
        return self.router.put()


class Child(Base):
    def __init__(self):
        super().__init__()

    def hello(self):
        return super().hello()
