from fastapi import Depends, HTTPException, Request
from security import required_scope


async def authorize(request: Request):
    route = request.scope.get("route")
    scope = required_scope(route)
    if scope is None:
        return
    principal = request.state.principal
    if not principal.allows(scope):
        raise HTTPException(status_code=403)


authorized = [Depends(authorize)]
