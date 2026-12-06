"""Persist the local network, financial receipts and simulation replay."""
from alembic import op

revision = "0002_network"
down_revision = "0001_bootstrap"


def upgrade():
    op.execute("""
        CREATE TABLE organizations (
            id uuid PRIMARY KEY, slug text UNIQUE NOT NULL, token_digest text UNIQUE NOT NULL,
            deployment jsonb NOT NULL, genesis text NOT NULL,
            reserve_floor_bps integer NOT NULL DEFAULT 2500 CHECK (reserve_floor_bps BETWEEN 0 AND 10000)
        );
        CREATE TABLE agents (
            id uuid PRIMARY KEY, org_id uuid NOT NULL REFERENCES organizations,
            position integer NOT NULL, name text NOT NULL, wallet text NOT NULL,
            role text NOT NULL, sector text NOT NULL, reserve bigint NOT NULL CHECK (reserve >= 0),
            UNIQUE (org_id, position), UNIQUE (org_id, wallet)
        );
        CREATE TABLE credit_requests (
            id uuid PRIMARY KEY, org_id uuid NOT NULL REFERENCES organizations,
            idempotency_key text NOT NULL, payload jsonb NOT NULL, UNIQUE (org_id, idempotency_key)
        );
        CREATE TABLE plans (
            id uuid PRIMARY KEY, request_id uuid NOT NULL REFERENCES credit_requests,
            payload jsonb NOT NULL, constraints jsonb NOT NULL, maturity bigint
        );
        CREATE TABLE loans (
            id uuid PRIMARY KEY REFERENCES plans, org_id uuid NOT NULL REFERENCES organizations,
            borrower_id uuid NOT NULL REFERENCES agents,
            status text NOT NULL CHECK (status IN ('active', 'repaid', 'defaulted')),
            outstanding_amount bigint NOT NULL CHECK (outstanding_amount >= 0),
            funded_amount bigint NOT NULL CHECK (funded_amount > 0),
            own_amount bigint NOT NULL, maturity bigint NOT NULL,
            recovery bigint NOT NULL DEFAULT 0, loss bigint NOT NULL DEFAULT 0
        );
        CREATE TABLE guarantees (
            loan_id uuid NOT NULL REFERENCES loans, guarantor_id uuid NOT NULL REFERENCES agents,
            max_amount bigint NOT NULL CHECK (max_amount > 0),
            remaining_amount bigint NOT NULL CHECK (remaining_amount BETWEEN 0 AND max_amount),
            claimed bigint NOT NULL DEFAULT 0 CHECK (claimed BETWEEN 0 AND max_amount),
            PRIMARY KEY (loan_id, guarantor_id)
        );
        CREATE TABLE payments (
            loan_id uuid NOT NULL REFERENCES loans, chain_id integer NOT NULL, tx_hash text NOT NULL,
            log_index integer NOT NULL, finality_status text NOT NULL, block_number bigint NOT NULL,
            type text NOT NULL, amount bigint NOT NULL,
            PRIMARY KEY (chain_id, tx_hash, log_index)
        );
        CREATE TABLE scenarios (
            id uuid PRIMARY KEY, org_id uuid NOT NULL REFERENCES organizations, inputs jsonb NOT NULL
        );
        CREATE TABLE simulation_runs (
            id uuid PRIMARY KEY, scenario_id uuid NOT NULL REFERENCES scenarios,
            status text NOT NULL, metrics jsonb NOT NULL
        );
        CREATE TABLE replay_events (
            run_id uuid NOT NULL REFERENCES simulation_runs, seq integer NOT NULL, type text NOT NULL,
            payload jsonb NOT NULL, PRIMARY KEY (run_id, seq)
        );
    """)


def downgrade():
    for table in ("replay_events", "simulation_runs", "scenarios", "payments", "guarantees",
                  "loans", "plans", "credit_requests", "agents", "organizations"):
        op.drop_table(table)
