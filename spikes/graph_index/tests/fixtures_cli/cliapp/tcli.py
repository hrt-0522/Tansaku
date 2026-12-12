import typer

app = typer.Typer()


@app.command()
def hello(name: str):
    _greet(name)


@app.callback()
def main_cb():
    pass


def _greet(n):
    return n
