"""Consola de administración.

Custodiada por un único nombre de usuario + contraseña del entorno
(ADMIN_USERNAME / ADMIN_PASSWORD). El administrador establece aquí la
configuración de tiempo de ejecución — LAMB, credenciales LTI y servicio de
IA de la universidad — y lee la URL de lanzamiento LTI para registrar en el LMS.

Los secretos son de escritura sola en el formulario: muestra si cada uno está
configurado, nunca su valor, y un campo en blanco al guardar significa
"mantener sin cambios"."""

import hmac

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from .. import config, sessions, settings_store
from .. import db

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _admin_ctx(request: Request, extra: dict | None = None) -> dict:
    ctx = {
        "settings": settings_store.public_view(),
        "configured": settings_store.is_configured(),
        "ia_configured": settings_store.is_ia_configured(),
        "lti_launch_url": config.LTI_LAUNCH_URL,
        "saved": request.query_params.get("saved") == "1",
        "session_token": request.cookies.get("tool_session") or request.query_params.get("session") or "",
        "tools": db.bloque4_tool_list(),
        "visibility": db.list_tool_visibility("", ""),
    }
    if extra:
        ctx.update(extra)
    return ctx


def _check_credentials(username: str, password: str) -> bool:
    # Comparación en tiempo constante en ambos campos
    return (
        hmac.compare_digest(username, config.ADMIN_USERNAME)
        and hmac.compare_digest(password, config.ADMIN_PASSWORD)
    )


@router.get("/admin/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request, "admin_login.html", {"error": None})


@router.post("/admin/login")
async def login(request: Request):
    form = await request.form()
    if not _check_credentials(form.get("username", ""), form.get("password", "")):
        return templates.TemplateResponse(
            request, "admin_login.html", {"error": "Credenciales inválidas."}, status_code=401
        )
    token = sessions.create_admin_session()
    response = RedirectResponse(url="/admin", status_code=303)
    response.set_cookie("admin_session", token, httponly=True, samesite="lax",
                        max_age=config.ADMIN_SESSION_HOURS * 3600)
    return response


@router.post("/admin/logout")
def logout(request: Request):
    token = request.cookies.get("admin_session")
    if token:
        from ..db import delete_admin_session
        delete_admin_session(token)
    response = RedirectResponse(url="/admin/login", status_code=303)
    response.delete_cookie("admin_session")
    return response


@router.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request):
    if not sessions.is_admin(request):
        return RedirectResponse(url="/admin/login", status_code=303)
    return templates.TemplateResponse(request, "admin.html", _admin_ctx(request))


@router.post("/admin/settings")
async def save_settings(request: Request):
    if not sessions.is_admin(request):
        return JSONResponse({"error": "no autorizado"}, status_code=401)
    form = await request.form()

    # Valores no secretos: siempre tomar lo enviado (si está presente).
    for key in ("lamb_api_base", "lti_consumer_key", "ia_base_url", "ia_model"):
        value = (form.get(key) or "").strip()
        if value:
            settings_store.set_value(key, value)

    # Valores secretos: actualizar solo cuando se proporcione un valor nuevo;
    # un campo en blanco significa "mantener el secreto actual".
    for key in ("lamb_api_key", "lti_secret", "ia_api_key"):
        value = (form.get(key) or "").strip()
        if value:
            settings_store.set_value(key, value)

    return RedirectResponse(url="/admin?saved=1", status_code=303)


# ---------------------------------------------------------------------------
# Gestión de visibilidad de herramientas para el alumnado
# ---------------------------------------------------------------------------

@router.get("/admin/visibility")
def admin_visibility(request: Request):
    if not sessions.is_admin(request):
        return JSONResponse({"error": "no autorizado"}, status_code=401)
    return JSONResponse(db.list_tool_visibility("", ""))


@router.post("/admin/visibility")
async def admin_set_visibility(request: Request):
    if not sessions.is_admin(request):
        return JSONResponse({"error": "no autorizado"}, status_code=401)
    form = await request.form()
    tool_id = (form.get("tool_id") or "").strip()
    tab_id = (form.get("tab_id") or "").strip()
    visible = (form.get("visible") or "1") == "1"
    if not tool_id:
        return JSONResponse({"error": "tool_id requerido"}, status_code=400)
    db.set_tool_visibility(tool_id, tab_id, "", visible, "")
    return RedirectResponse(url="/admin?saved=1", status_code=303)
