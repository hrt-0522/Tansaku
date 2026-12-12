import click


@click.group()
def cli():
    pass


@cli.command()
def sync():
    pass


@click.command()
def single():
    pass
