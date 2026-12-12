from fastapi import FastAPI

from .naming import make_id

app = FastAPI(generate_unique_id_function=make_id)


@app.get("/")
def root():
    return 1
