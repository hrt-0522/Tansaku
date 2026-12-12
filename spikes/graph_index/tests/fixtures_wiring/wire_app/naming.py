from pydantic import BaseModel, field_validator


def make_id(route):
    return route.name


def never():
    only_from_never()


def only_from_never():
    pass


class Item(BaseModel):
    name: str

    @field_validator("name")
    def check(cls, v):
        return v
