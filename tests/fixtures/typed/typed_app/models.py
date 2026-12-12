class User:
    def display(self):
        return "u"


class Repo:
    def get(self, uid) -> "User":
        return User()
