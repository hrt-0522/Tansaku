class Client:
    def get(self):
        return self._send()

    def _send(self):
        return 1

    def _unused(self):
        return 2


def helper():
    return 1


def internal():
    return 2
