"""Verify application requests against the project's Supabase Auth service."""
import os
from dataclasses import dataclass
from typing import Annotated

import httpx
from fastapi import Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


@dataclass(frozen=True)
class Actor:
    id: str
    role: str

    def own_id(self, claimed_id: object | None = None) -> str:
        if claimed_id is not None and str(claimed_id) != self.id:
            raise HTTPException(403, "Account does not match the signed-in user.")
        return self.id


async def verified_actor(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))],
) -> Actor:
    if credentials is None:
        raise HTTPException(401, "Sign in to continue.", headers={"WWW-Authenticate": "Bearer"})
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = (
        os.getenv("SUPABASE_PUBLISHABLE_KEY") or os.getenv("SUPABASE_ANON_KEY")
        or os.getenv("SUPABASE_SECRET_KEY") or os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    )
    if not url or not key:
        raise HTTPException(503, "Authentication is unavailable.")
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(f"{url}/auth/v1/user", headers={
                "apikey": key, "Authorization": f"Bearer {credentials.credentials}",
            })
        if response.status_code in (401, 403):
            raise HTTPException(401, "Your session has expired.")
        response.raise_for_status()
        user = response.json()
        role = user.get("app_metadata", {}).get("role")
        return Actor(user["id"], role if role in ("ADMIN", "DOMAIN_EXPERT") else "GENERAL_USER")
    except (httpx.HTTPError, KeyError, ValueError) as error:
        raise HTTPException(503, "Authentication is unavailable.") from error


Session = Annotated[Actor, Depends(verified_actor)]


async def optional_actor(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))],
) -> Actor | None:
    """For endpoints that also work signed out (the chatbot): no token -> None, a valid token -> the actor,
    a bad or expired token -> 401. If the auth service itself is unreachable, carry on signed out."""
    if credentials is None:
        return None
    try:
        return await verified_actor(credentials)
    except HTTPException as error:
        if error.status_code == 503:
            return None
        raise


OptionalSession = Annotated[Actor | None, Depends(optional_actor)]


def require_clinician(actor: Session) -> Actor:
    if actor.role != "DOMAIN_EXPERT":
        raise HTTPException(403, "A clinician account is required.")
    return actor


def require_admin(actor: Session) -> Actor:
    if actor.role != "ADMIN":
        raise HTTPException(403, "An administrator account is required.")
    return actor


Clinician = Annotated[Actor, Depends(require_clinician)]
Admin = Annotated[Actor, Depends(require_admin)]


def clinician_query(actor: Clinician, clinician_id: str | None = Query(None)) -> str:
    return actor.own_id(clinician_id)


ClinicianID = Annotated[str, Depends(clinician_query)]
