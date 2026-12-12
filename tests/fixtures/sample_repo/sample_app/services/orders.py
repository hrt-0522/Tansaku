from ..util import log, retry


class OrderService:
    def __init__(self, db):
        self.db = db

    def place(self, payload):
        self._validate(payload)
        kind = payload["kind"]
        handler = getattr(self, "handle_" + kind)
        handler(payload)
        DISPATCH[kind](payload)
        log("placed")
        return self.db.save(payload)

    def _validate(self, payload):
        if not payload:
            raise ValueError("empty")

    def handle_express(self, payload):
        return 1

    @retry
    def handle_normal(self, payload):
        return 2


def _ship_express(p):
    return p


def _ship_normal(p):
    return p


DISPATCH = {"express": _ship_express, "normal": _ship_normal}
