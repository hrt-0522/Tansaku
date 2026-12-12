class Session:
    def save(self, x):
        return x


def get_db():
    return Session()
