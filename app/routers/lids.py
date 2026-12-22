"""Rueda LIDS — Diagnóstico de Ecodiseño — rutas /demo/lids y /tools/lids.

Accesible para profesorado y alumnado (si el profesorado no la ha ocultado).
La IA es opcional y se llama desde el backend con la configuración de /admin.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from .. import ia_client, settings_store
from ..tools import lids, lids_data as D
from ._common import render_tool_page, require_ia_error, tool_state_key

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

_SESSIONS: dict[str, dict] = {}
TOOL_ID = "lids"
INSTRUCTOR_ONLY = False


def _state(key: str) -> dict:
    if key not in _SESSIONS:
        _SESSIONS[key] = {"modo": "producto", "respuestas": {}, "nombre": "", "desc": "",
                          "scores": None, "resultado": None}
    return _SESSIONS[key]


def _modelos() -> list[str]:
    try:
        return ia_client.modelos_configurados()
    except Exception:
        return list(D.MODELOS_GEMINI)


def _datos_payload() -> dict:
    modelos = _modelos()
    return {
        "modelos": modelos,
        "default": modelos[0] if modelos else D.MODELOS_GEMINI[1],
        "ia_configurada": settings_store.is_ia_configured(),
    }


def _payload(state: dict) -> dict:
    return {
        "dimensiones": D.DIMENSIONES,
        "preguntas": lids.preguntas(state["modo"]),
        "opciones": D.OPCIONES,
        "modelos": _modelos(),
        "sugerencias_locales": D.SUGERENCIAS_LOCALES,
    }


# ---------------------------------------------------------------------------
# Páginas
# ---------------------------------------------------------------------------

@router.get("/demo/lids", response_class=HTMLResponse)
def demo_page(request: Request):
    return render_tool_page(
        request, templates, tool_id=TOOL_ID, template="lids.html",
        instructor_only=INSTRUCTOR_ONLY, base="/demo/lids",
    )


@router.get("/tools/lids", response_class=HTMLResponse)
def tools_page(request: Request):
    return render_tool_page(
        request, templates, tool_id=TOOL_ID, template="lids.html",
        instructor_only=INSTRUCTOR_ONLY, base="/tools/lids",
    )


# ---------------------------------------------------------------------------
# APIs
# ---------------------------------------------------------------------------

@router.get("/demo/lids/datos")
def demo_datos():
    st = _state("demo")
    return JSONResponse({"ok": True, "modo": st["modo"], "ia_configurada": settings_store.is_ia_configured(), **_payload(st)})


@router.get("/tools/lids/datos")
def lti_datos(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    st = _state(key)
    return JSONResponse({"ok": True, "modo": st["modo"], "ia_configurada": settings_store.is_ia_configured(), **_payload(st)})


async def _modo(key: str, request: Request):
    b = await request.json()
    st = _state(key)
    st["modo"] = "servicio" if b.get("modo") == "servicio" else "producto"
    return JSONResponse({"ok": True, "modo": st["modo"], **_payload(st)})


@router.post("/demo/lids/modo")
async def demo_modo(request: Request):
    return await _modo("demo", request)


@router.post("/tools/lids/modo")
async def lti_modo(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return await _modo(key, request)


async def _iniciar(key: str, request: Request):
    b = await request.json()
    st = _state(key)
    st["modo"] = "servicio" if b.get("modo") == "servicio" else "producto"
    st["nombre"] = (b.get("nombre") or "").strip()
    st["desc"] = (b.get("desc") or "").strip()
    st["respuestas"] = {}
    st["scores"] = None
    st["resultado"] = None
    return JSONResponse({"ok": True, "preguntas": lids.preguntas(st["modo"])})


@router.post("/demo/lids/iniciar")
async def demo_iniciar(request: Request):
    return await _iniciar("demo", request)


@router.post("/tools/lids/iniciar")
async def lti_iniciar(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return await _iniciar(key, request)


async def _respuesta(key: str, request: Request):
    b = await request.json()
    st = _state(key)
    st["respuestas"][str(b.get("indice"))] = int(b.get("valor", 0))
    return JSONResponse({"ok": True})


@router.post("/demo/lids/respuesta")
async def demo_respuesta(request: Request):
    return await _respuesta("demo", request)


@router.post("/tools/lids/respuesta")
async def lti_respuesta(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return await _respuesta(key, request)


def _finalizar(key: str) -> JSONResponse:
    st = _state(key)
    scores = lids.calcular_scores(st["respuestas"], st["modo"])
    st["scores"] = scores
    resumen = lids.resumen(scores, st["nombre"], st["modo"])
    sug = lids.sugerencias_locales(scores)
    st["resultado"] = {"scores": scores, "resumen": resumen, "sugerencias": sug}
    return JSONResponse({
        "ok": True, "scores": scores, "resumen": resumen,
        "sugerencias": sug,
        "mapa": lids.mapa_preguntas_por_dim(st["modo"]),
        "dimensiones": D.DIMENSIONES,
        "respuestas": st["respuestas"],
        "preguntas": lids.preguntas(st["modo"]),
    })


@router.post("/demo/lids/finalizar")
async def demo_finalizar():
    return _finalizar("demo")


@router.post("/tools/lids/finalizar")
async def lti_finalizar(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return _finalizar(key)


async def _sugerencias_ia(key: str):
    err = require_ia_error()
    if err is not None:
        return err
    st = _state(key)
    scores = st.get("scores") or lids.calcular_scores(st["respuestas"], st["modo"])
    r = await lids.generar_sugerencias_ia(scores, st["nombre"], st["desc"], st["modo"])
    return JSONResponse(r)


@router.post("/demo/lids/sugerencias-ia")
async def demo_sugerencias_ia():
    return await _sugerencias_ia("demo")


@router.post("/tools/lids/sugerencias-ia")
async def lti_sugerencias_ia(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return await _sugerencias_ia(key)


def _exportar(key: str) -> JSONResponse:
    import datetime as _dt

    st = _state(key)
    data = {
        "fecha": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        "producto": {"nombre": st["nombre"], "desc": st["desc"]},
        "modo": st["modo"], "respuestas": st["respuestas"],
        "scores": st.get("scores", {}), "dimensiones": D.DIMENSIONES,
        "preguntas": lids.preguntas(st["modo"]),
    }
    return JSONResponse(data,
                        headers={"Content-Disposition": 'attachment; filename="diagnostico-lids.json"'})


@router.get("/demo/lids/exportar")
def demo_exportar():
    return _exportar("demo")


@router.get("/tools/lids/exportar")
def lti_exportar(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return _exportar(key)


def _reset_state(key: str) -> None:
    _SESSIONS[key] = {"modo": "producto", "respuestas": {}, "nombre": "", "desc": "",
                      "scores": None, "resultado": None}


@router.post("/demo/lids/reset")
async def demo_reset():
    _reset_state("demo")
    return JSONResponse({"ok": True})


@router.post("/tools/lids/reset")
async def lti_reset(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    _reset_state(key)
    return JSONResponse({"ok": True})
