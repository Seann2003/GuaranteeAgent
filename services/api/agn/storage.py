"""Organization authorization and shared database operations."""
from hashlib import sha256
import os
from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import psycopg
from psycopg.rows import dict_row

from . import chain

bearer = HTTPBearer(auto_error=False)


def db():
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=3, row_factory=dict_row) as connection:
        yield connection


def digest(token):
    return sha256(token.encode()).hexdigest()


def scope(connection=Depends(db), credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if credentials is None:
        raise HTTPException(401, "Demo authorization required")
    org = connection.execute("SELECT * FROM organizations WHERE token_digest = %s FOR UPDATE",
                             (digest(credentials.credentials),)).fetchone()
    if org is None:
        raise HTTPException(401, "Invalid demo authorization")
    return org


def require_org(org, identifier: UUID):
    if org["id"] != identifier:
        raise HTTPException(404, "Organization not found")


def deployment(org):
    if org["genesis"] != chain.identity():
        raise HTTPException(409, "This demo belongs to an earlier local chain. Create a new demo.")
    return org["deployment"]


def agents(connection, org):
    return connection.execute("SELECT * FROM agents WHERE org_id = %s ORDER BY position", (org["id"],)).fetchall()


def as_agent_map(connection, org):
    return {str(agent["id"]): agent for agent in agents(connection, org)}


def require_agent(index, identifier):
    agent = index.get(str(identifier))
    if agent is None:
        raise HTTPException(404, "Agent not found")
    return agent


def credit(connection, org, identifier):
    row = connection.execute("SELECT * FROM credit_requests WHERE id = %s AND org_id = %s",
                             (identifier, org["id"])).fetchone()
    if not row:
        raise HTTPException(404, "Credit request not found")
    return row
