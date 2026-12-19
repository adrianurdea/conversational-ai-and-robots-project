#!/bin/sh
# GROUP 1: NEW FILE
# Starts our module on the course server. Loads the git-ignored .env (CLTL_AMQP_URL, CLTL_TENANT, LLM_*) and
# never prints it.
cd "$(dirname "$0")/.." || exit 1
[ -f .env ] || { echo "Missing .env with CLTL_AMQP_URL and CLTL_TENANT"; exit 1; }
# a tenant given on the command line wins over .env, e.g. CLTL_TENANT=<robot tenant> scripts/run_module.sh
TENANT_FROM_COMMAND_LINE="$CLTL_TENANT"
set -a; . ./.env; set +a
[ -n "$TENANT_FROM_COMMAND_LINE" ] && export CLTL_TENANT="$TENANT_FROM_COMMAND_LINE"
[ -f config/custom.config ] || cp config/custom.config.example config/custom.config
exec .venv/bin/python src/main.py
