"""Utilidades comunes para las páginas y APIs de las herramientas del bloque."""

from __future__ import annotations

from fastapi import HTTPException
from fastapi.responses import HTMLResponse

from .. import db, sessions, settings_store


def html_error(title: str, message: str, status_code: int) -> HTMLResponse:
    return HTMLResponse(
        f"<!DOCTYPE html><html lang='es'><head><meta charset='utf-8'><title>{title}</title></head>"
        f"<body style='font-family:system-ui,sans-serif;max-width:640px;margin:60px auto;padding:0 16px'>"
        f"<h1>{title}</h1><p>{message}</p>"
        f"<p><a href='/demo'>Ir a la vista de demostración</a></p></body></html>",
        status_code=status_code,
    )


def check_tool_access(session: dict, tool_id: str, instructor_only: bool) -> None:
    """Lanza 403 si la sesión no puede usar la herramienta."""
    is_instructor = bool(session["is_instructor"])
    if instructor_only and not is_instructor:
        raise HTTPException(status_code=403, detail="Se requiere el rol de profesorado.")
    if not is_instructor and not db.is_tool_visible_for_students(
        tool_id, "", session["consumer_guid"], session["resource_link_id"]
    ):
        raise HTTPException(status_code=403, detail="Esta herramienta está oculta para el alumnado.")


def tool_state_key(request, tool_id: str, instructor_only: bool) -> str:
    """Devuelve la clave de estado para una llamada /tools/* validada."""
    session = sessions.resolve_session(request)
    check_tool_access(session, tool_id, instructor_only)
    return session["token"]


def render_tool_page(
    request,
    templates,
    *,
    tool_id: str,
    template: str,
    instructor_only: bool,
    base: str,
    extra: dict | None = None,
):
    """Renderiza una página /demo/<tool> o /tools/<tool> con control de acceso."""
    if base.startswith("/demo"):
        if not db.is_tool_visible_for_students(tool_id, "", "", ""):
            return html_error("Oculto para el alumnado", "Esta herramienta está oculta por el profesorado.", 403)
        token = "demo"
    else:
        try:
            session = sessions.resolve_session(request)
        except HTTPException as e:
            return html_error("Sesión no válida", "Lanza la herramienta desde el LMS.", e.status_code)
        is_instructor = bool(session["is_instructor"])
        if instructor_only and not is_instructor:
            return html_error("Solo profesorado", "Esta herramienta está reservada al profesorado.", 403)
        if not is_instructor and not db.is_tool_visible_for_students(
            tool_id, "", session["consumer_guid"], session["resource_link_id"]
        ):
            return html_error("Oculto para el alumnado", "Esta herramienta está oculta por el profesorado.", 403)
        token = session["token"]

    context = {
        "session_token": token,
        "base": base,
        "ia_configurada": settings_store.is_ia_configured(),
    }
    if extra:
        context.update(extra)
    return templates.TemplateResponse(request, template, context)


def require_ia_error():
    """Devuelve una respuesta 503 si la IA no está configurada, o None."""
    from fastapi.responses import JSONResponse
    from .. import ia_client

    try:
        ia_client.configuracion()
    except ia_client.IANotConfigured as e:
        return JSONResponse({"error": str(e)}, status_code=503)
    return None
