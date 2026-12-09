SHELL := /bin/bash
COMPOSE := docker compose
MOCK := http://localhost:8080

.DEFAULT_GOAL := help

help: ## Show this help
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) \
		| awk 'BEGIN{FS=":.*?## "}{printf "  \033[1m%-12s\033[0m %s\n", $$1, $$2}'

.env:
	@test -f .env || (cp .env.example .env && echo "created .env")

up: .env ## Start everything and import the workflows
	$(COMPOSE) up --build -d
	./scripts/import-workflows.sh

down: ## Stop everything, keep the n8n database
	$(COMPOSE) down

clean: ## Stop everything and delete the n8n database
	$(COMPOSE) down -v

logs: ## Tail n8n and the mock stack
	$(COMPOSE) logs -f n8n mock-stack

run: ## Trigger one pass over the intake sheet
	@curl -sS -X POST http://localhost:5678/webhook/run-intake \
		-H 'content-type: application/json' -d '{}' >/dev/null \
		&& echo "triggered — watch $(MOCK)"

reset: ## Put the sheet, CRM, payments, Slack and run log back to seed
	@curl -sS -X POST $(MOCK)/admin/reset | python3 -m json.tool

break-payments: ## Make the next payment call fail 3× (demonstrates retry + alert)
	@curl -sS -X POST $(MOCK)/admin/chaos -H 'content-type: application/json' \
		-d '{"payments_fail_next": 3}' | python3 -m json.tool

break-payments-hard: ## Make the next 6 payment calls fail (exhausts retries)
	@curl -sS -X POST $(MOCK)/admin/chaos -H 'content-type: application/json' \
		-d '{"payments_fail_next": 6}' | python3 -m json.tool

inject: ## Drop a new record into the sheet mid-demo
	@curl -sS -X POST $(MOCK)/sheets/rows -H 'content-type: application/json' -d '{ \
		"record_id": "ORD-4418", "company": "Marwick Clinical Supply", \
		"contact_name": "Elena Marwick", "email": "elena@marwicksupply.test", \
		"country": "US", "amount": 3250.00, "currency": "usd", "type": "new_order", \
		"message": "Confirming the order from Tuesday. Invoice to accounts payable please." \
	}' | python3 -m json.tool

stats: ## Show the run log summary
	@curl -sS $(MOCK)/runs/stats | python3 -m json.tool

sheet: ## Show the intake sheet as the workflow left it
	@curl -sS $(MOCK)/sheets/rows | python3 -m json.tool

test: ## Run the mock stack test suite
	$(COMPOSE) run --rm --no-deps mock-stack python -m pytest -q

.PHONY: help up down clean logs run reset break-payments break-payments-hard inject stats sheet test
