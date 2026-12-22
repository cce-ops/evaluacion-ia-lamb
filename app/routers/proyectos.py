"""Evaluador de Proyectos (ProjectJudge) — rutas /demo/proyectos y /tools/proyectos.

Herramienta reservada al profesorado. La IA se llama desde el backend usando la
configuración de /admin (sin claves en el navegador).
"""

from __future__ import annotations

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.templating import Jinja2Templates

from .. import ia_client, settings_store
from ..tools import extract
from ..tools import proyectos_evaluate as evaluate
from ..tools import proyectos_report as report
from ..tools.proyectos_ai import AVAILABLE_MODELS, DEFAULT_MODEL, JsonFallbackClient, build_chain
from ._common import render_tool_page, require_ia_error, tool_state_key

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

_SESSIONS: dict[str, dict] = {}
TOOL_ID = "proyectos"
INSTRUCTOR_ONLY = True


def _state(key: str) -> dict:
    if key not in _SESSIONS:
        _SESSIONS[key] = {"rubrica": None, "documento": None, "referencias": [], "informe": None}
    return _SESSIONS[key]


def _modelos() -> list[str]:
    try:
        return ia_client.modelos_configurados()
    except Exception:
        return list(AVAILABLE_MODELS)


def _datos_payload() -> dict:
    modelos = _modelos()
    return {
        "modelos": modelos,
        "default": modelos[0] if modelos else DEFAULT_MODEL,
        "ia_configurada": settings_store.is_ia_configured(),
    }


def _ia_key() -> str:
    return settings_store.get("ia_api_key") or ""


def _ia_model() -> str:
    modelos = _modelos()
    return modelos[0] if modelos else DEFAULT_MODEL


# ---------------------------------------------------------------------------
# Páginas
# ---------------------------------------------------------------------------

@router.get("/demo/proyectos", response_class=HTMLResponse)
def demo_page(request: Request):
    return render_tool_page(
        request, templates, tool_id=TOOL_ID, template="proyectos.html",
        instructor_only=INSTRUCTOR_ONLY, base="/demo/proyectos",
        extra={"paso": "rubrica"},
    )


@router.get("/tools/proyectos", response_class=HTMLResponse)
def tools_page(request: Request):
    return render_tool_page(
        request, templates, tool_id=TOOL_ID, template="proyectos.html",
        instructor_only=INSTRUCTOR_ONLY, base="/tools/proyectos",
        extra={"paso": "rubrica"},
    )


# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------

@router.get("/demo/proyectos/datos")
def demo_datos():
    return JSONResponse(_datos_payload())


@router.get("/tools/proyectos/datos")
def lti_datos(request: Request):
    tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return JSONResponse(_datos_payload())


# ---------------------------------------------------------------------------
# Paso 1: Rúbrica
# ---------------------------------------------------------------------------

async def _rubrica_archivo(key: str, file: UploadFile):
    data = await file.read()
    try:
        text = extract.read_rubric_file(file.filename or "rubrica", data)
        return JSONResponse({"ok": True, "text": text})
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=400)


@router.post("/demo/proyectos/rubrica/archivo")
async def demo_rubrica_archivo(file: UploadFile = File(...)):
    return await _rubrica_archivo("demo", file)


@router.post("/tools/proyectos/rubrica/archivo")
async def lti_rubrica_archivo(request: Request, file: UploadFile = File(...)):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return await _rubrica_archivo(key, file)


async def _rubrica_interpretar(key: str, request: Request):
    err = require_ia_error()
    if err is not None:
        return err
    b = await request.json()
    try:
        rubrica = evaluate.parse_rubric(
            b.get("text", ""),
            JsonFallbackClient(_ia_key(), build_chain(_ia_model())),
        )
        _state(key)["rubrica"] = rubrica
        return JSONResponse({"ok": True, "rubrica": rubrica})
    except Exception as e:
        return JSONResponse({"error": f"{type(e).__name__}: {e}"}, status_code=502)


@router.post("/demo/proyectos/rubrica/interpretar")
async def demo_rubrica_interpretar(request: Request):
    return await _rubrica_interpretar("demo", request)


@router.post("/tools/proyectos/rubrica/interpretar")
async def lti_rubrica_interpretar(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return await _rubrica_interpretar(key, request)


async def _rubrica_confirmar(key: str, request: Request):
    b = await request.json()
    _state(key)["rubrica"] = b.get("rubrica")
    return JSONResponse({"ok": True})


@router.post("/demo/proyectos/rubrica/confirmar")
async def demo_rubrica_confirmar(request: Request):
    return await _rubrica_confirmar("demo", request)


@router.post("/tools/proyectos/rubrica/confirmar")
async def lti_rubrica_confirmar(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return await _rubrica_confirmar(key, request)


# ---------------------------------------------------------------------------
# Paso 2: Documentos
# ---------------------------------------------------------------------------

async def _documento_subir(key: str, file: UploadFile):
    data = await file.read()
    try:
        doc = extract.extract_document(file.filename or "informe", data)
        st = _state(key)
        st["documento"] = doc
        return JSONResponse({
            "ok": True,
            "resumen": {
                "fileName": doc["fileName"], "secciones": len(doc["sections"]),
                "figuras": len(doc["figures"]), "palabras": doc["stats"]["words"],
                "warnings": doc["warnings"],
                "titulos": [{"title": s["title"], "text": s["text"][:100]} for s in doc["sections"]],
            },
            "estimacion": evaluate.estimate(doc, st["referencias"]),
        })
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=400)


@router.post("/demo/proyectos/documento/subir")
async def demo_documento_subir(file: UploadFile = File(...)):
    return await _documento_subir("demo", file)


@router.post("/tools/proyectos/documento/subir")
async def lti_documento_subir(request: Request, file: UploadFile = File(...)):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return await _documento_subir(key, file)


async def _referencia_anadir(key: str, file: UploadFile):
    st = _state(key)
    if len(st["referencias"]) >= 2:
        return JSONResponse({"error": "Máximo 2 informes de referencia."}, status_code=400)
    try:
        data = await file.read()
        doc = extract.extract_document(file.filename or "referencia", data)
        st["referencias"].append({
            "fileName": doc["fileName"], "format": doc["format"],
            "text": doc["text"][:10000], "stats": doc["stats"],
        })
        return JSONResponse({"ok": True, "referencias": len(st["referencias"])})
    except Exception as e:
        return JSONResponse({"error": f"No se pudo añadir la referencia: {e}"}, status_code=400)


@router.post("/demo/proyectos/referencia/anadir")
async def demo_referencia_anadir(file: UploadFile = File(...)):
    return await _referencia_anadir("demo", file)


@router.post("/tools/proyectos/referencia/anadir")
async def lti_referencia_anadir(request: Request, file: UploadFile = File(...)):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return await _referencia_anadir(key, file)


async def _referencia_quitar(key: str, request: Request):
    b = await request.json()
    st = _state(key)
    st["referencias"] = [r for r in st["referencias"] if r["fileName"] != b.get("fileName")]
    return JSONResponse({"ok": True, "referencias": len(st["referencias"])})


@router.post("/demo/proyectos/referencia/quitar")
async def demo_referencia_quitar(request: Request):
    return await _referencia_quitar("demo", request)


@router.post("/tools/proyectos/referencia/quitar")
async def lti_referencia_quitar(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return await _referencia_quitar(key, request)


async def _evaluar(key: str, request: Request):
    err = require_ia_error()
    if err is not None:
        return err
    st = _state(key)
    if not st.get("rubrica") or not st.get("documento"):
        return JSONResponse({"error": "Faltan la rúbrica o el informe."}, status_code=400)
    try:
        histories = []

        def on_progress(p):
            histories.append(p)

        result = evaluate.orchestrate(
            _ia_key(), _ia_model(), st["documento"], st["referencias"],
            st["rubrica"], on_progress=on_progress,
        )
        st["informe"] = result
        return JSONResponse({"ok": True, "report": result})
    except Exception as e:
        return JSONResponse({"error": f"{type(e).__name__}: {e}"}, status_code=502)


@router.post("/demo/proyectos/evaluar")
async def demo_evaluar(request: Request):
    return await _evaluar("demo", request)


@router.post("/tools/proyectos/evaluar")
async def lti_evaluar(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return await _evaluar(key, request)


# ---------------------------------------------------------------------------
# Paso 3: Resultados y exportación
# ---------------------------------------------------------------------------

@router.get("/demo/proyectos/informe")
def demo_informe():
    st = _state("demo")
    if not st.get("informe"):
        return JSONResponse({"error": "No hay informe evaluado."}, status_code=404)
    return JSONResponse(st["informe"])


@router.get("/tools/proyectos/informe")
def lti_informe(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    st = _state(key)
    if not st.get("informe"):
        return JSONResponse({"error": "No hay informe evaluado."}, status_code=404)
    return JSONResponse(st["informe"])


def _export_md(st: dict) -> Response:
    if not st.get("informe"):
        return Response("No hay informe", status_code=404)
    md = report.to_markdown(st["informe"])
    nombre = st["informe"]["document"]["fileName"].rsplit(".", 1)[0] + "-evaluacion.md"
    return Response(md, media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@router.get("/demo/proyectos/exportar/md")
def demo_export_md():
    return _export_md(_state("demo"))


@router.get("/tools/proyectos/exportar/md")
def lti_export_md(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return _export_md(_state(key))


def _export_docx(st: dict) -> Response:
    if not st.get("informe"):
        return Response("No hay informe", status_code=404)
    data = report.to_docx_bytes(st["informe"])
    nombre = st["informe"]["document"]["fileName"].rsplit(".", 1)[0] + "-evaluacion.docx"
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


@router.get("/demo/proyectos/exportar/docx")
def demo_export_docx():
    return _export_docx(_state("demo"))


@router.get("/tools/proyectos/exportar/docx")
def lti_export_docx(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    return _export_docx(_state(key))


def _reset_state(key: str) -> None:
    _SESSIONS[key] = {"rubrica": None, "documento": None, "referencias": [], "informe": None}


@router.post("/demo/proyectos/reset")
async def demo_reset():
    _reset_state("demo")
    return JSONResponse({"ok": True})


@router.post("/tools/proyectos/reset")
async def lti_reset(request: Request):
    key = tool_state_key(request, TOOL_ID, INSTRUCTOR_ONLY)
    _reset_state(key)
    return JSONResponse({"ok": True})
