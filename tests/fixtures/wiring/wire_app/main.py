from fastapi import FastAPI

from .naming import Item, make_id

app = FastAPI(generate_unique_id_function=make_id)


@app.get("/")
def root():
    return 1


@app.post("/items")
def create_item(item: Item):
    return item
