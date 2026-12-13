def helper():
    return 1


def helper():  # noqa: F811  同じ名前で定義し直す
    return used_by_second()


def used_by_second():
    return 2


def make(flag):
    if flag:

        def inner():
            return helper()

        return inner

    def inner():
        return 3

    return inner


if __name__ == "__main__":
    make(True)
