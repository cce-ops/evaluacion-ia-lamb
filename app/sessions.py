"""Gestión de sesiones de herramienta y de administración.

Las sesiones de herramienta se emiten tras un lanzamiento LTI válido y se
persisten en SQLite (tabla `sessions`) para que sobrevivan a reinicios. Se
reciben por cookie, cabecera `X-Session-Token` o parámetro `?session=`
(fallback seguro para iframes de LMS).

Las sesiones de administración están separadas (tabla `admin_sessions`).
"""

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from . import config, db


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create_session(user_id: int, resource_link_id: str, consumer_guid: str,
                   is_instructor: bool, hours: int | None = None) -> str:
    """Crea y persiste una sesión de herramienta. Devuelve el token."""
    token = secrets.token_urlsafe(32)
    ttl = hours if hours is not None else config.SESSION_HOURS
    expires = (datetime.now(timezone.utc) + timedelta(hours=ttl)).isoformat(timespec="seconds")
    with db.get_conn() as conn:
        conn.execute(
            """INSERT INTO sessions (token, user_id, resource_link_id, consumer_guid,
                                     is_instructor, created_at, expires_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (token, user_id, resource_link_id, consumer_guid, int(is_instructor),
             now_iso(), expires),
        )
    return token


def get_session(token: str):
    """Devuelve la fila de sesión si existe y no ha expirado, o None."""
    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM sessions WHERE token = ?", (token,)
        ).fetchone()
    if row is None:
        return None
    if datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc):
        return None
    return row


def delete_session(token: str) -> None:
    with db.get_conn() as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))


def resolve_session(request) -> dict:
    """Devuelve la sesión de la petición actual (cookie, cabecera o ?session=)."""
    token = (
        request.cookies.get("tool_session")
        or request.headers.get("X-Session-Token")
        or request.query_params.get("session")
    )
    if not token:
        raise HTTPException(status_code=401, detail="No hay sesión: lanza la herramienta desde el LMS.")
    session = get_session(token)
    if session is None:
        raise HTTPException(status_code=401, detail="Sesión no encontrada o caducada: vuelve a lanzar la herramienta.")
    return session


def require_instructor(request) -> dict:
    session = resolve_session(request)
    if not session["is_instructor"]:
        raise HTTPException(status_code=403, detail="Se requiere el rol de profesorado.")
    return session


def require_student(request) -> dict:
    session = resolve_session(request)
    if session["is_instructor"]:
        raise HTTPException(status_code=403, detail="El profesorado no puede usar la vista de estudiante.")
    return session


# --- Sesiones de administración ----------------------------------------------

def create_admin_session(hours: int | None = None) -> str:
    token = secrets.token_urlsafe(32)
    ttl = hours if hours is not None else config.ADMIN_SESSION_HOURS
    expires = (datetime.now(timezone.utc) + timedelta(hours=ttl)).isoformat(timespec="seconds")
    db.create_admin_session(token, expires)
    return token


def get_admin_session(token: str):
    return db.get_admin_session(token)


def is_admin(request) -> bool:
    token = request.cookies.get("admin_session")
    if not token:
        return False
    row = get_admin_session(token)
    if row is None:
        return False
    if datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc):
        return False
    return True
