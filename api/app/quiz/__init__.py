"""Quiz engine (FR-30..33, tech spec §6.3, YAA-63).

* `engine`  pure functions, integer arithmetic only: scores, bands, ranking, tie-breakers,
            worth-exploring, strengths, reality-check set choice
* `content` the 30 items in KB `display_order`, the tie-breaker statements, option codes
* `flow`    which step comes next (pure)
* `store`   quiz_response / interest_score persistence (PostgreSQL + interface)
* `service` the answer batch: idempotent by `client_seq` (ADR-0012)
"""
