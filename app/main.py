"""Evaluación con IA (Bloque 4) — aplicación LAMB con LTI 1.1.

Reúne en una sola app las cuatro herramientas del bloque:
  - Evaluador de Presentaciones (SlideJudge)
  - Evaluador de Proyectos (ProjectJudge)
  - Generador y corrector de Exámenes
  - Rueda LIDS — Diagnóstico de Ecodiseño

Entrada única: /lti/launch -> /tools (selector). Vista de revisión: /demo.
Toda la IA se llama desde el backend con la configuración de /admin.
"""

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import db, settings_store
from .routers import (
    admin,
    api,
    examenes,
    lids,
    lti_launch,
    presentaciones,
    proyectos,
    selector,
)

app = FastAPI(
    title="Evaluación con IA (Bloque 4) — LAMB",
    docs_url=None,
    redoc_url=None,
)


@app.on_event("startup")
def _startup() -> None:
    db.init_db()
    settings_store.seed_from_env()


@app.get("/healthz")
def healthz() -> JSONResponse:
    return JSONResponse({"status": "ok"})


app.include_router(admin.router)
app.include_router(lti_launch.router)
app.include_router(selector.router)
app.include_router(presentaciones.router)
app.include_router(proyectos.router)
app.include_router(examenes.router)
app.include_router(lids.router)
app.include_router(api.router)

app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")
