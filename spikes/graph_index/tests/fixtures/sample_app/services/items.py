from ..util import log


def find(item_id):
    log("find")
    return _load(item_id)


def _load(item_id):
    return {"id": item_id}
