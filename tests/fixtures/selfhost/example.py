from fastapi import Depends, FastAPI

app = FastAPI()


def get_token():
    return "t"


@app.get("/x")
def read_x(token=Depends(get_token)):
    return token
