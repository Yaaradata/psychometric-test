# One command: `make up`. Targets are thin wrappers over docker compose.
COMPOSE ?= docker compose

.PHONY: demo-kb up up-app down logs psql purge test test-db check-env ps
up: ## db + migrate + KB seed (the stack that exists on main today)
	./scripts/init-env.sh
	$(COMPOSE) up -d --build --wait db
	$(COMPOSE) up --build --exit-code-from migrate migrate
up-app: ## everything, including api and web (once api/ and app/ are merged)
	./scripts/init-env.sh
	$(COMPOSE) --profile app up -d --build --wait
demo-kb: ## local demo only: load and approve a tagged TEST copy of 6 wave1 careers, so the report can be built (see scripts/demo-kb.sh)
	./scripts/demo-kb.sh
down: ## stop; `make down V=-v` also deletes the database volume (full reset)
	$(COMPOSE) --profile app down $(V)
logs:
	$(COMPOSE) --profile app logs -f --tail=100 $(S)
ps:
	$(COMPOSE) --profile app ps
psql: ## psql as the owner inside the db container
	$(COMPOSE) exec db psql -U careerguide -d careerguide
purge: ## run the nightly purge and determinism replay once, now (api container, admin pool)
	$(COMPOSE) exec api python -m app.jobs all
test-db: ## db schema tests against a throwaway Postgres container (never the shared one)
	./scripts/test-db.sh
test: test-db
check-env:
	./scripts/check-env-example.sh
