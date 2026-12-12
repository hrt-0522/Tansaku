class FastAPI:
    def get(self, path):
        def decorator(fn):
            return fn

        return decorator
