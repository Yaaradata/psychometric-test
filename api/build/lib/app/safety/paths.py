"""One definition of "an admin path", shared by every check (C5, C7, C1)."""

ADMIN_PREFIX = "/api/admin"


def is_admin_path(path: str) -> bool:
    return path == ADMIN_PREFIX or path.startswith(ADMIN_PREFIX + "/")
