def log(msg):
    print(msg)


def retry(fn):
    def wrapper(*args, **kwargs):
        return fn(*args, **kwargs)

    return wrapper


def unused_helper():
    return 42
