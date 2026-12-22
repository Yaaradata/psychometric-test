"""Two runtime DB pools (C1). See docs/architecture.md section 6.

Student code takes `student_engine` from `app.db.student` and has no way to reach the
admin pool: the admin dependency is a different function that refuses any request outside
`/api/admin/`, and a test scans the student modules for imports of `app.db.admin`.
"""

from app.db.pools import Pools

__all__ = ["Pools"]
