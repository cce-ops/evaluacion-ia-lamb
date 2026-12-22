"""Generador y corrector de exámenes — rutas /demo/examenes y /tools/examenes.

Herramienta reservada al profesorado. La IA se llama desde el backend con la
configuración de /admin (sin claves en el navegador).
"""

from __future__ import annotations

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from .. import ia_client, settings_store
from ..tools import examenes_exam as exam_mod
from ..tools import examenes_providers as providers
from ._common import render_tool_page, require_ia_error, tool_state_key

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

_SESSIONS: dict[str, dict] = {}
TOOL_ID = "examenes"
INSTRUCTOR_ONLY = True


def _state(key: str) -> dict:
    if key not in _SESSIONS:
        _SESSIONS[key] = {"exam": None, "answers": None, "grade": None, "material": "", "fileName": ""}
    return _SESSIONS[key]


def _modelos() -> list[str]:
    try:
        return ia_client.modelos_configurados()
    except Exception:
        return list(providers.MODELS_ORDER)


def _datos_payload() -> dict:
    modelos = _modelos()
    return {
        "modelos": modelos,
        "default": modelos[0] if modelos else providers.DEFAULT_MODEL,
        "ia_configurada": settings_store.is_ia_configured(),
    }


def _ia_key() -> str:
    return settings_store.get("ia_api_key") or ""


def _ia_model() -> str:
    modelos = _modelos()
    return modelos[0] if modelos else providers.DEFAULT_MODEL


# ---------------------------------------------------------------------------
# Páginas
# ---------------------------------------------------------------------------

@router.get("/demo/examenes", response_class=HTMLResponse)
def demo_page(request: Request):
    return render_tool_page(
        request, templates, tool_id=TOOL_ID, template="examenes.html",
        instructor_only=INSTRUCTOR_ONLY, base="/demo/examenes",
    )


@router.get("/tools/examenes", response_class=HTMLResponse)
def tools_page(request: Request):
    return render_tool_page(
        request, templates, tool_id=TOOL_ID, template="examenes.html",
        instructor_only=INSTRUCTOR_ONLY, base="/tools/examenes",
    )


# ---------------------------------------------------------------------------
# APIs
# ---------------------------------------------------------------------------

@router.get("/demo/examenes/datos")
def demo_datos():
    return JSONResponse(_datos_payload())


@router.get("/tools/examenes/datos")
def lti_datos(request: Request):
    tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return JSONResponse(_datos_payload())


def _demo_exam_state(key: str):
    from ..tools.examenes_demo import DEMO_EXAM

    e = exam_mod.normalize_exam(dict(DEMO_EXAM))
    _state(key)["exam"] = e
    return e


@router.post("/demo/examenes/demoexam")
async def demo_examen():
    e = _demo_exam_state("demo")
    return JSONResponse({"ok": True, "exam": e})


@router.post("/tools/examenes/demoexam")
async def lti_demoexam(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    e = _demo_exam_state(key)
    return JSONResponse({"ok": True, "exam": e})


async def _material(key: str, file: UploadFile):
    data = await file.read()
    try:
        text = exam_mod.extract_material(file.filename or "apuntes", data)
        state = _state(key)
        state["material"] = text
        state["fileName"] = file.filename or "apuntes"
        return JSONResponse({"ok": True, "chars": len(text), "fileName": state["fileName"]})
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=400)


@router.post("/demo/examenes/material")
async def demo_material(file: UploadFile = File(...)):
    return await _material("demo", file)


@router.post("/tools/examenes/material")
async def lti_material(request: Request, file: UploadFile = File(...)):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return await _material(key, file)


async def _materiales(key: str, files: list[UploadFile]):
    parts, images = [], []
    for f in files:
        data = await f.read()
        text = exam_mod.extract_material(f.filename or "apuntes", data)
        parts.append(f"===== {f.filename} =====\n{text}")
        if (f.filename or "").lower().endswith(".docx"):
            try:
                import base64
                import io
                import zipfile
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    for n in z.namelist():
                        if n.startswith("word/media/"):
                            b = z.read(n)
                            images.append("data:image/png;base64," + base64.b64encode(b).decode())
            except Exception:
                pass
    combined = "\n\n".join(parts)
    state = _state(key)
    state["material"] = combined
    state["fileName"] = files[0].filename if files else "apuntes"
    state["images"] = images
    return JSONResponse({"ok": True, "text": combined, "count": len(files), "images": images})


@router.post("/demo/examenes/materiales")
async def demo_materiales(files: list[UploadFile] = File(...)):
    return await _materiales("demo", files)


@router.post("/tools/examenes/materiales")
async def lti_materiales(request: Request, files: list[UploadFile] = File(...)):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return await _materiales(key, files)


async def _generar(key: str, request: Request):
    err = require_ia_error()
    if err is not None:
        return err
    b = await request.json()
    state = _state(key)
    material = b.get("material") or state.get("material", "")
    if not material:
        return JSONResponse({"error": "Sube primero los apuntes."}, status_code=400)
    try:
        logs = []
        e = exam_mod.generate_exam(
            material, "apuntes", b.get("instrucciones", ""),
            _ia_key(), _ia_model(),
            on_attempt=lambda m: logs.append(m),
        )
        state["exam"] = e
        state["logs"] = logs
        return JSONResponse({"ok": True, "exam": e, "logs": logs})
    except Exception as ex:
        return JSONResponse({"error": f"{type(ex).__name__}: {ex}"}, status_code=502)


@router.post("/demo/examenes/generar")
async def demo_generar(request: Request):
    return await _generar("demo", request)


@router.post("/tools/examenes/generar")
async def lti_generar(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return await _generar(key, request)


async def _corregir(key: str, request: Request):
    err = require_ia_error()
    if err is not None:
        return err
    b = await request.json()
    state = _state(key)
    examen = b.get("exam") or state.get("exam")
    if not examen:
        return JSONResponse({"error": "Genera primero un examen."}, status_code=400)
    state["exam"] = examen
    try:
        g = exam_mod.grade_exam(
            examen, b.get("answers", {}), _ia_key(), _ia_model(),
        )
        state["grade"] = g
        return JSONResponse({"ok": True, "grade": g})
    except Exception as ex:
        return JSONResponse({"error": f"{type(ex).__name__}: {ex}"}, status_code=502)


@router.post("/demo/examenes/corregir")
async def demo_corregir(request: Request):
    return await _corregir("demo", request)


@router.post("/tools/examenes/corregir")
async def lti_corregir(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return await _corregir(key, request)


async def _analizar(key: str, request: Request):
    err = require_ia_error()
    if err is not None:
        return err
    b = await request.json()
    r = exam_mod.analyze_development(
        b.get("problema", ""), b.get("solucion", ""),
        b.get("desarrollo", ""), _ia_key(), _ia_model(),
    )
    return JSONResponse({"ok": True, **r})


@router.post("/demo/examenes/analizar")
async def demo_analizar(request: Request):
    return await _analizar("demo", request)


@router.post("/tools/examenes/analizar")
async def lti_analizar(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return await _analizar(key, request)


def _reset_state(key: str) -> None:
    _SESSIONS[key] = {"exam": None, "answers": None, "grade": None, "material": "", "fileName": ""}


@router.post("/demo/examenes/reset")
async def demo_reset():
    _reset_state("demo")
    return JSONResponse({"ok": True})


@router.post("/tools/examenes/reset")
async def lti_reset(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    _reset_state(key)
    return JSONResponse({"ok": True})
