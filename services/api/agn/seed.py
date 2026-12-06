"""Idempotent foundation seed. Demo entities will be added by the registry slice."""
import os

import psycopg


if __name__ == "__main__":
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5) as conn:
        conn.execute(
            "INSERT INTO local_installations (name) VALUES (%s) ON CONFLICT DO NOTHING",
            ("agn-local",),
        )
