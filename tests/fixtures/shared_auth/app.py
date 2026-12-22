from fastapi import FastAPI
import catalog
import session
from deps import authorized

API_PREFIX = "/v2"
app = FastAPI()
for router in (catalog, session):
    app.include_router(router.router, prefix=API_PREFIX, dependencies=authorized)
