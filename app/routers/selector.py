"""Selector único del Bloque 4 — Evaluación con IA.

`/tools` es la entrada de producción (tras validar el lanzamiento LTI) y
`/demo` es la vista de revisión sin autenticación. Ambos listan las cuatro
herramientas del bloque; las tarjetas de herramientas reservadas al
profesorado solo aparecen al profesorado.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from .. import db, sessions, settings_store
from ._common import html_error

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

TOOLS = [
    {
        "id": "presentaciones",
        "icon": "🎯",
        "label": "Evaluador de Presentaciones",
        "desc": "Analiza diapositivas con IA: contenido, estructura, diseño y comunicación.",
        "instructor_only": False,
    },
    {
        "id": "proyectos",
        "icon": "⚖️",
        "label": "Evaluador de Proyectos",
        "desc": "Evalúa informes de proyectos con rúbrica, referencias y síntesis.",
        "instructor_only": True,
    },
    {
        "id": "examenes",
        "icon": "📝",
        "label": "Generador de Exámenes",
        "desc": "Genera y corrige exámenes a partir de apuntes, con IA.",
        "instructor_only": True,
    },
    {
        "id": "lids",
        "icon": "🌿",
        "label": "Rueda LIDS — Diagnóstico de Ecodiseño",
        "desc": "Diagnóstico guiado de producto o servicio con la rueda LIDS.",
        "instructor_only": False,
    },
]


def _visible_tools(session: dict | None, demo: bool) -> list[dict]:
    out = []
    for tool in TOOLS:
        if demo or session is None:
            visible = True
        else:
            is_instructor = bool(session["is_instructor"])
            visible = is_instructor or (
                not tool["instructor_only"]
                and db.is_tool_visible_for_students(
                    tool["id"], "", session["consumer_guid"], session["resource_link_id"]
                )
            )
        if visible:
            out.append({**tool, "href": f"/{'demo' if demo else 'tools'}/{tool['id']}"})
    return out


@router.get("/", include_in_schema=False)
def root():
    return RedirectResponse(url="/demo", status_code=303)


@router.get("/demo", response_class=HTMLResponse)
def demo_selector(request: Request):
    tools = _visible_tools(None, demo=True)
    return templates.TemplateResponse(request, "selector.html", {
        "tools": tools,
        "demo": True,
        "session_token": "demo",
        "is_instructor": False,
        "ia_configurada": settings_store.is_ia_configured(),
    })


@router.get("/tools", response_class=HTMLResponse)
def tools_selector(request: Request):
    try:
        session = sessions.resolve_session(request)
    except Exception as e:
        status = getattr(e, "status_code", 401)
        return html_error("Sesión no válida", "Lanza la herramienta desde el aula virtual.", status)
    tools = _visible_tools(session, demo=False)
    token = session["token"]
    for t in tools:
        t["href"] = f"{t['href']}?session={token}"
    return templates.TemplateResponse(request, "selector.html", {
        "tools": tools,
        "demo": False,
        "session_token": token,
        "is_instructor": bool(session["is_instructor"]),
        "ia_configurada": settings_store.is_ia_configured(),
    })


@router.get("/portal", include_in_schema=False)
def portal_alias(request: Request):
    query = str(request.url.query or "")
    return RedirectResponse(url="/tools" + (f"?{query}" if query else ""), status_code=303)
