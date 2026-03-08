VENV   := .venv
PYTHON := $(VENV)/bin/python3
PID    := .todoist-helper.pid
LOG    := todoist-helper.log

.PHONY: setup start stop restart debug status logs logs-follow help

help: ## Show this help
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-15s %s\n", $$1, $$2}'

setup: ## Create venv and install deps
	python3 -m venv $(VENV)
	$(VENV)/bin/pip install -e .

start: ## Start service in background
	@if [ -f $(PID) ] && kill -0 $$(cat $(PID)) 2>/dev/null; then \
		echo "Already running (PID $$(cat $(PID)))"; \
	else \
		nohup $(PYTHON) -m todoist_helper >> $(LOG) 2>&1 & \
		echo $$! > $(PID); \
		echo "Started (PID $$!)"; \
	fi

stop: ## Stop service
	@if [ -f $(PID) ] && kill -0 $$(cat $(PID)) 2>/dev/null; then \
		kill $$(cat $(PID)); \
		rm -f $(PID); \
		echo "Stopped"; \
	else \
		rm -f $(PID); \
		echo "Not running"; \
	fi

restart: stop start ## Restart service

debug: restart ## Restart and follow logs
	@echo ""
	@echo "⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️"
	@echo "  УБЕДИТЕСЬ ЧТО ВЫ ТОЧНО ВКЛЮЧИЛИ VPN"
	@echo "⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️⚠️"
	@echo ""
	@tail -f $(LOG)

status: ## Check if running
	@if [ -f $(PID) ] && kill -0 $$(cat $(PID)) 2>/dev/null; then \
		echo "Running (PID $$(cat $(PID)))"; \
	else \
		rm -f $(PID); \
		echo "Not running"; \
	fi

logs: ## Show last 100 log lines
	@tail -100 $(LOG)

logs-follow: ## Follow log in real time
	@tail -f $(LOG)
