class Client:
    def get(self):
        return self._send()

    def _send(self):
        return 1

    def _unused(self):
        return 2


class Point:
    def __init__(self):
        self.x = 1

    def __eq__(self, other):
        return True


def helper():
    return Point()


def internal():
    return 2
