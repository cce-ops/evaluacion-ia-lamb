"""Evaluador de Presentaciones (SlideJudge) — rutas /demo/presentaciones y /tools/presentaciones.

Accesible para profesorado y alumnado (si el profesorado no la ha ocultado).
La IA se llama siempre desde el backend con la configuración de /admin.
"""

from __future__ import annotations

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from .. import ia_client, settings_store
from ..tools import presentaciones_evaluate as eval_mod
from ..tools import presentaciones_slides as slides_mod
from ._common import render_tool_page, require_ia_error, tool_state_key

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

_SESSIONS: dict[str, dict] = {}
TOOL_ID = "presentaciones"
INSTRUCTOR_ONLY = False


def _state(key: str) -> dict:
    if key not in _SESSIONS:
        _SESSIONS[key] = {
            "rubric": None, "examples": [], "slides": [], "fileName": "", "result": None,
        }
    return _SESSIONS[key]


def _modelos() -> list[str]:
    try:
        return ia_client.modelos_configurados()
    except Exception:
        return [m["id"] for m in slides_mod.GEMINI_MODELS]


def _datos_payload() -> dict:
    modelos = _modelos()
    return {
        "modelos": modelos,
        "default": modelos[0] if modelos else slides_mod.DEFAULT_MODEL,
        "ia_configurada": settings_store.is_ia_configured(),
    }


# ---------------------------------------------------------------------------
# Páginas
# ---------------------------------------------------------------------------

@router.get("/demo/presentaciones", response_class=HTMLResponse)
def demo_page(request: Request):
    return render_tool_page(
        request, templates, tool_id=TOOL_ID, template="presentaciones.html",
        instructor_only=INSTRUCTOR_ONLY, base="/demo/presentaciones",
    )


@router.get("/tools/presentaciones", response_class=HTMLResponse)
def tools_page(request: Request):
    return render_tool_page(
        request, templates, tool_id=TOOL_ID, template="presentaciones.html",
        instructor_only=INSTRUCTOR_ONLY, base="/tools/presentaciones",
    )


# ---------------------------------------------------------------------------
# APIs
# ---------------------------------------------------------------------------

@router.get("/demo/presentaciones/datos")
def demo_datos():
    return JSONResponse(_datos_payload())


@router.get("/tools/presentaciones/datos")
def lti_datos(request: Request):
    tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return JSONResponse(_datos_payload())


@router.post("/demo/presentaciones/rubrica/archivo")
async def demo_rubrica_archivo(file: UploadFile = File(...)):
    data = await file.read()
    try:
        text = slides_mod.read_rubric(file.filename or "rubrica", data)
        _state("demo")["rubric"] = {"text": text, "source": file.filename}
        return JSONResponse({"ok": True, "text": text, "source": file.filename})
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=400)


@router.post("/tools/presentaciones/rubrica/archivo")
async def lti_rubrica_archivo(request: Request, file: UploadFile = File(...)):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    data = await file.read()
    try:
        text = slides_mod.read_rubric(file.filename or "rubrica", data)
        _state(key)["rubric"] = {"text": text, "source": file.filename}
        return JSONResponse({"ok": True, "text": text, "source": file.filename})
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=400)


@router.post("/demo/presentaciones/rubrica/guardar")
async def demo_rubrica_guardar(request: Request):
    b = await request.json()
    text = (b.get("text") or "").strip()
    _state("demo")["rubric"] = {"text": text, "source": b.get("source") or "Manual"} if text else None
    return JSONResponse({"ok": True})


@router.post("/tools/presentaciones/rubrica/guardar")
async def lti_rubrica_guardar(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    b = await request.json()
    text = (b.get("text") or "").strip()
    _state(key)["rubric"] = {"text": text, "source": b.get("source") or "Manual"} if text else None
    return JSONResponse({"ok": True})


@router.post("/demo/presentaciones/referencia/anadir")
async def demo_referencia_anadir(file: UploadFile = File(...)):
    data = await file.read()
    try:
        s = slides_mod.process_file(file.filename or "referencia", data)
        st = _state("demo")
        st["examples"].append({
            "id": str(len(st["examples"]) + 1), "name": file.filename or "referencia",
            "label": (file.filename or "referencia").rsplit(".", 1)[0],
            "slides": s,
        })
        return JSONResponse({"ok": True, "count": len(st["examples"]), "slides": len(s)})
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=400)


@router.post("/tools/presentaciones/referencia/anadir")
async def lti_referencia_anadir(request: Request, file: UploadFile = File(...)):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    data = await file.read()
    try:
        s = slides_mod.process_file(file.filename or "referencia", data)
        st = _state(key)
        st["examples"].append({
            "id": str(len(st["examples"]) + 1), "name": file.filename or "referencia",
            "label": (file.filename or "referencia").rsplit(".", 1)[0],
            "slides": s,
        })
        return JSONResponse({"ok": True, "count": len(st["examples"]), "slides": len(s)})
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=400)


@router.post("/demo/presentaciones/referencia/quitar")
async def demo_referencia_quitar(request: Request):
    b = await request.json()
    st = _state("demo")
    st["examples"] = [e for e in st["examples"] if e["id"] != b.get("id")]
    return JSONResponse({"ok": True, "count": len(st["examples"])})


@router.post("/tools/presentaciones/referencia/quitar")
async def lti_referencia_quitar(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    b = await request.json()
    st = _state(key)
    st["examples"] = [e for e in st["examples"] if e["id"] != b.get("id")]
    return JSONResponse({"ok": True, "count": len(st["examples"])})


@router.post("/demo/presentaciones/presentacion/subir")
async def demo_presentacion_subir(file: UploadFile = File(...)):
    data = await file.read()
    try:
        s = slides_mod.process_file(file.filename or "presentacion", data)
        if not s:
            raise ValueError("No se pudieron extraer diapositivas válidas del archivo.")
        st = _state("demo")
        st["slides"] = s
        st["fileName"] = file.filename or "presentacion"
        st["result"] = None
        return JSONResponse({"ok": True, "count": len(s), "fileName": st["fileName"]})
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=400)


@router.post("/tools/presentaciones/presentacion/subir")
async def lti_presentacion_subir(request: Request, file: UploadFile = File(...)):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    data = await file.read()
    try:
        s = slides_mod.process_file(file.filename or "presentacion", data)
        if not s:
            raise ValueError("No se pudieron extraer diapositivas válidas del archivo.")
        st = _state(key)
        st["slides"] = s
        st["fileName"] = file.filename or "presentacion"
        st["result"] = None
        return JSONResponse({"ok": True, "count": len(s), "fileName": st["fileName"]})
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=400)


async def _evaluar(key: str, request: Request):
    err = require_ia_error()
    if err is not None:
        return err
    st = _state(key)
    if not st["slides"]:
        return JSONResponse({"error": "Sube primero una presentación."}, status_code=400)
    try:
        logs = []
        modelos = _modelos()
        r = await eval_mod.evaluate(
            st["slides"], modelos[0] if modelos else slides_mod.DEFAULT_MODEL,
            (st["rubric"] or {}).get("text", ""),
            (st["rubric"] or {}).get("source", ""),
            st["examples"],
            on_progress=lambda m: logs.append(m),
        )
        st["result"] = r
        images = [{"slideNumber": s["pageNumber"],
                   "dataUrl": f'data:{s["mimeType"]};base64,{s["base64"]}'}
                  for s in st["slides"]]
        return JSONResponse({"ok": True, "result": r, "logs": logs, "images": images})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=502)


@router.post("/demo/presentaciones/evaluar")
async def demo_evaluar(request: Request):
    return await _evaluar("demo", request)


@router.post("/tools/presentaciones/evaluar")
async def lti_evaluar(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return await _evaluar(key, request)


@router.get("/demo/presentaciones/resultado")
def demo_resultado():
    st = _state("demo")
    images = [{"slideNumber": s["pageNumber"],
               "dataUrl": f'data:{s["mimeType"]};base64,{s["base64"]}'}
              for s in st["slides"]]
    return JSONResponse({"result": st.get("result"), "images": images})


@router.get("/tools/presentaciones/resultado")
def lti_resultado(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    st = _state(key)
    images = [{"slideNumber": s["pageNumber"],
               "dataUrl": f'data:{s["mimeType"]};base64,{s["base64"]}'}
              for s in st["slides"]]
    return JSONResponse({"result": st.get("result"), "images": images})


def _reset_state(key: str) -> None:
    _SESSIONS[key] = {
        "rubric": None, "examples": [], "slides": [], "fileName": "", "result": None,
    }


@router.post("/demo/presentaciones/reset")
async def demo_reset():
    _reset_state("demo")
    return JSONResponse({"ok": True})


@router.post("/tools/presentaciones/reset")
async def lti_reset(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    _reset_state(key)
    return JSONResponse({"ok": True})
