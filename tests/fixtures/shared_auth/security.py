PUBLIC_OPERATIONS = frozenset({"begin"})
ADMIN_OPERATIONS = frozenset({"audit_log"})
SAFE_METHODS = frozenset({"GET", "HEAD"})


def required_scope(route):
    if route.name in PUBLIC_OPERATIONS:
        return None
    if route.name in ADMIN_OPERATIONS:
        return "admin"
    return "read" if (route.methods or set()) <= SAFE_METHODS else "operate"
