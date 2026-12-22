from fastapi import Depends, HTTPException, Request
from fastapi.routing import APIRoute
from security import required_scope


async def authorize(request: Request):
    principal = request.user
    route = request.scope.get("route")
    scope = required_scope(route) if isinstance(route, APIRoute) else "read"
    request.state.principal = principal
    if scope is None:
        return
    if principal is None:
        raise HTTPException(status_code=401)
    if principal.disabled:
        raise HTTPException(status_code=403)
    if not principal.allows(scope):
        raise HTTPException(status_code=403)


authorized = [Depends(authorize)]
