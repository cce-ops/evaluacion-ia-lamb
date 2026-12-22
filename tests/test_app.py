"""Pruebas del Bloque 4 fusionado — Evaluación con IA (4 herramientas).

Cubren: selector, permisos por rol/visibilidad, LTI 1.1, y los flujos de las
cuatro herramientas con la IA simulada (sin red ni claves externas).
"""

from __future__ import annotations

import io
import json
import os
import time
from pathlib import Path

os.environ.setdefault("ADMIN_USERNAME", "admin")
os.environ.setdefault("ADMIN_PASSWORD", "admin123")
os.environ.setdefault("PUBLIC_BASE_URL", "http://testserver")
os.environ.setdefault("TOOL_DB_PATH", "/tmp/opencode/test_eval_ia_pytest.db")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app import db, ia_client, sessions, settings_store  # noqa: E402
from app.lti import validation  # noqa: E402
from app.tools import lids as lids_mod  # noqa: E402
from app.tools import presentaciones_evaluate  # noqa: E402
from app.tools.examenes_demo import DEMO_EXAM  # noqa: E402

DB_FILE = Path(os.environ["TOOL_DB_PATH"])


def _resp(text: str) -> dict:
    return {"candidates": [{"content": {"parts": [{"text": text}]}}]}


def _resp_json(obj: dict) -> dict:
    return _resp(json.dumps(obj, ensure_ascii=False))


SLIDEJUDGE_RESULT = {
    "overallAssessment": "Correcto",
    "summary": "Presentación clara y bien estructurada.",
    "criteria": [{"name": "Estructura", "feedback": "Orden lógico correcto."}],
    "slides": [{"slideNumber": 1, "title": "Portada", "strengths": ["Clara"], "improvements": ["Añadir fecha"]}],
}

RUBRIC = {
    "criteria": [{
        "id": "c1", "name": "Calidad técnica", "description": "Calidad global",
        "maxScore": 10, "levels": [{"label": "Bien", "descriptor": "Cumple", "score": 10}],
    }],
    "scale": {"min": 0, "max": 10}, "source": "Manual",
}

MAP = {"slots": [], "summary": "Informe de prueba", "titles": []}

SECTION = {
    "criteria": [{"criterionId": "c1", "score": 8, "maxScore": 10, "evidence": "Buen desarrollo",
                  "feedback": "Correcto", "evaluable": True}],
    "strengths": ["Buen desarrollo"], "improvements": ["Añadir conclusiones"], "figureNotes": [],
}

SYNTHESIS = {
    "overallAssessment": "Correcto", "summary": "Buen informe en general.",
    "strengths": ["Claridad"], "improvements": ["Conclusiones"],
    "coherenceNotes": ["Coherente"], "referenceComparison": "Sin referencias",
    "about": "Informe de ingeniería.", "nextSteps": ["Mejorar conclusiones"],
}

LIDS_TEXT = (
    "## Materiales (2.0/5)\n"
    "• Elige materiales reciclados y de baja huella (menos impacto ambiental en la extracción).\n"
    "• Reduce el número de materiales distintos para facilitar el reciclaje al final de la vida útil.\n"
    "• Evita materiales compuestos difíciles de separar y documenta su origen.\n\n"
    "## Fin de vida (2.5/5)\n"
    "• Diseña las piezas para poder desmontarlas fácilmente con herramientas sencillas.\n"
    "• Indica en el propio producto cómo separar los materiales para su reciclaje.\n"
    "• Ofrece un plan de recogida o reparación que alargue la vida útil del producto.\n"
)

QUIZ = {
    "titulo": "Cuestionario de prueba",
    "asignatura": "Ingeniería",
    "preguntas": [{
        "id": "q1", "enunciado": "¿Cuál es la unidad de tensión?",
        "opciones": [
            {"id": "a", "texto": "Pascal"}, {"id": "b", "texto": "Metro"},
            {"id": "c", "texto": "Kilogramo"}, {"id": "d", "texto": "Segundo"},
        ],
        "opcion_correcta": "a", "justificacion": "La tensión se mide en Pa (N/m²).",
    }],
}

INFOGRAFIA = {
    "titulo": "Resistencia de materiales",
    "subtitulo": "Conceptos clave",
    "secciones": [{
        "icono": "📐", "titulo": "Tensión", "contenido": "Fuerza por unidad de superficie.",
        "datos": ["σ = F/A", "Unidad: Pa"],
    }],
    "recomendaciones_visuales": "Usar colores sobrios.",
}


@pytest.fixture(scope="module")
def client():
    if DB_FILE.exists():
        DB_FILE.unlink()
    with TestClient(app) as c:
        db.init_db()
        yield c


@pytest.fixture(autouse=True)
def _clean_visibility():
    yield
    for tool in ("presentaciones", "proyectos", "examenes", "lids"):
        try:
            db.set_tool_visibility(tool, "", "", True)
        except Exception:
            pass


def _session(instructor: bool) -> str:
    uid = db.upsert_user(
        f"u-{time.time_ns()}", "ctx-eval",
        "profe" if instructor else "alumno", "Persona Test", "test@example.com",
    )
    return sessions.create_session(uid, "rl-eval", "ctx-eval", instructor)


@pytest.fixture
def fake_ia(monkeypatch):
    settings_store.set_value("ia_base_url", "http://ia.test")
    settings_store.set_value("ia_api_key", "test-key")
    settings_store.set_value("ia_model", "fake-model")

    async def fake_async(prompt, *, partes_extra=None, system=None, modelos=None,
                         temperature=0.3, max_tokens=1200, response_schema=None,
                         json_mode=False, timeout=120.0, on_progress=None, **kw):
        props = (response_schema or {}).get("properties", {})
        if "overallAssessment" in props and "slides" in props:
            return _resp_json(SLIDEJUDGE_RESULT)
        if "preguntas" in props:
            return _resp_json(QUIZ)
        if "recomendaciones_visuales" in props:
            return _resp_json(INFOGRAFIA)
        if "Puntuaciones LIDS" in (prompt or "") or (partes_extra and "Puntuaciones LIDS" in str(partes_extra)):
            return _resp(LIDS_TEXT)
        return _resp_json({})

    def fake_sync(prompt, *, partes_extra=None, system=None, modelos=None,
                  temperature=0.3, max_tokens=1200, response_schema=None,
                  json_mode=False, timeout=120.0, on_progress=None,
                  intentos=2, retraso=3.0, **kw):
        props = (response_schema or {}).get("properties", {})
        if "scale" in props and "criteria" in props:
            return _resp_json(RUBRIC)
        if "slots" in props:
            return _resp_json(MAP)
        if "figureNotes" in props:
            return _resp_json(SECTION)
        if "coherenceNotes" in props:
            return _resp_json(SYNTHESIS)
        if system and "EXAM_SYSTEM_PROMPT" in system or (system and "diseñas exámenes" in system):
            return _resp_json(DEMO_EXAM)
        if system and "analiz" in system.lower():
            return _resp_json({"diagnosis": "El desarrollo es correcto.", "suggestions": ["Revisa unidades"]})
        if system and "corrig" in system.lower():
            return _resp_json({"score": 4, "feedback": "Respuesta correcta.", "missing": []})
        return _resp_json({"score": 4, "feedback": "Respuesta correcta.", "missing": []})

    monkeypatch.setattr(ia_client, "generar_texto", fake_async)
    monkeypatch.setattr(ia_client, "generar_texto_sync", fake_sync)
    monkeypatch.setattr(presentaciones_evaluate, "generar_texto", fake_async)
    monkeypatch.setattr(lids_mod, "generar_texto", fake_async)


def _launch(client, roles: str):
    p = {
        "lti_message_type": "basic-lti-launch-request",
        "lti_version": "LTI-1p0",
        "oauth_consumer_key": "key123",
        "oauth_version": "1.0",
        "oauth_nonce": str(time.time_ns()),
        "oauth_timestamp": str(int(time.time())),
        "oauth_signature_method": "HMAC-SHA1",
        "resource_link_id": "link-1",
        "tool_consumer_instance_guid": "guid-1",
        "user_id": f"user-{time.time_ns()}",
        "roles": roles,
        "lis_person_name_full": "Persona Prueba",
    }
    settings_store.set_value("lti_consumer_key", "key123")
    settings_store.set_value("lti_secret", "secret123")
    p["oauth_signature"] = validation.compute_signature(p, "POST", "http://testserver/lti/launch", "secret123")
    return client.post("/lti/launch", data=p, follow_redirects=False)


def test_healthz_y_paginas(client):
    assert client.get("/healthz").status_code == 200
    for path in ("/demo", "/demo/presentaciones", "/demo/proyectos", "/demo/examenes", "/demo/lids"):
        assert client.get(path).status_code == 200, path
    for path in ("/static/presentaciones.js", "/static/proyectos.js", "/static/examenes.js", "/static/lids.js", "/static/style.css"):
        assert client.get(path).status_code == 200, path


def test_selector_y_permisos_por_rol(client):
    prof = _session(True)
    alum = _session(False)
    rp = client.get(f"/tools?session={prof}")
    assert rp.status_code == 200
    for text in ("Evaluador de Presentaciones", "Evaluador de Proyectos", "Generador de Exámenes", "Rueda LIDS"):
        assert text in rp.text
    ra = client.get(f"/tools?session={alum}")
    assert ra.status_code == 200
    assert "Evaluador de Presentaciones" in ra.text
    assert "Rueda LIDS" in ra.text
    assert "Evaluador de Proyectos" not in ra.text
    assert "Generador de Exámenes" not in ra.text

    assert client.get(f"/tools/proyectos?session={alum}").status_code == 403
    assert client.get(f"/tools/examenes?session={alum}").status_code == 403
    assert client.get(f"/tools/presentaciones?session={alum}").status_code == 200
    assert client.get(f"/tools/lids?session={alum}").status_code == 200
    assert client.get(f"/tools/proyectos?session={prof}").status_code == 200
    assert client.get(f"/tools/examenes?session={prof}").status_code == 200

    assert client.get(f"/tools/proyectos/datos?session={alum}").status_code == 403
    assert client.get(f"/tools/presentaciones/datos?session={alum}").status_code == 200


def test_visibilidad_alumnado(client):
    prof = _session(True)
    alum = _session(False)
    db.set_tool_visibility("presentaciones", "", "", False)
    ra = client.get(f"/tools?session={alum}")
    assert "Evaluador de Presentaciones" not in ra.text
    assert client.get(f"/tools/presentaciones?session={alum}").status_code == 403
    assert client.get(f"/tools/presentaciones/datos?session={alum}").status_code == 403
    # El profesorado sigue viendo y usando la herramienta.
    rp = client.get(f"/tools?session={prof}")
    assert "Evaluador de Presentaciones" in rp.text
    assert client.get(f"/tools/presentaciones?session={prof}").status_code == 200
    assert client.get(f"/tools/presentaciones/datos?session={prof}").status_code == 200


def test_lti_launch_y_selector(client):
    r = _launch(client, "Instructor")
    assert r.status_code == 303, r.text[:300]
    loc = r.headers["location"]
    assert loc.startswith("/tools?session=")
    assert client.get(loc).status_code == 200
    r2 = _launch(client, "Learner")
    assert r2.status_code == 303
    assert client.get(r2.headers["location"]).status_code == 200


def test_flujo_presentaciones(client, fake_ia):
    prof = _session(True)
    # Rúbrica manual
    r = client.post(f"/tools/presentaciones/rubrica/guardar?session={prof}", json={"text": "Claridad y estructura"})
    assert r.status_code == 200 and r.json()["ok"]
    # Subir PDF mínimo generado con PyMuPDF
    import fitz
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Diapositiva de prueba")
    pdf = doc.tobytes()
    doc.close()
    r = client.post(f"/tools/presentaciones/presentacion/subir?session={prof}",
                    files={"file": ("demo.pdf", pdf, "application/pdf")})
    assert r.status_code == 200, r.text
    assert r.json()["count"] >= 1
    # Evaluar
    r = client.post(f"/tools/presentaciones/evaluar?session={prof}")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["ok"] is True
    assert data["result"]["overallAssessment"] == "Correcto"
    assert data["images"]
    # Resultado persistido y reset
    r = client.get(f"/tools/presentaciones/resultado?session={prof}")
    assert r.json()["result"]["summary"].startswith("Presentación")
    assert client.post(f"/tools/presentaciones/reset?session={prof}").status_code == 200


def test_flujo_proyectos(client, fake_ia):
    prof = _session(True)
    # Rúbrica por texto e interpretación con IA
    r = client.post(f"/tools/proyectos/rubrica/interpretar?session={prof}",
                    json={"text": "Calidad técnica 100%"})
    assert r.status_code == 200, r.text
    assert r.json()["rubrica"]["criteria"][0]["id"] == "c1"
    # Subir informe Markdown
    md = "# Introducción\n\nEste informe analiza una estructura metálica.\n\n# Cálculos\n\nSe dimensiona la viga con criterios de resistencia.\n"
    r = client.post(f"/tools/proyectos/documento/subir?session={prof}",
                    files={"file": ("informe.md", md.encode(), "text/markdown")})
    assert r.status_code == 200, r.text
    assert r.json()["resumen"]["secciones"] >= 1
    # Evaluar
    r = client.post(f"/tools/proyectos/evaluar?session={prof}")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["ok"] is True
    assert data["report"]["synthesis"]["overallAssessment"] == "Correcto"
    # Informe y exportaciones
    r = client.get(f"/tools/proyectos/informe?session={prof}")
    assert r.status_code == 200 and r.json()["synthesis"]
    r = client.get(f"/tools/proyectos/exportar/md?session={prof}")
    assert r.status_code == 200 and "Correcto" in r.text
    r = client.get(f"/tools/proyectos/exportar/docx?session={prof}")
    assert r.status_code == 200 and r.content[:2] == b"PK"
    assert client.post(f"/tools/proyectos/reset?session={prof}").status_code == 200


def test_flujo_examenes(client, fake_ia):
    prof = _session(1 if False else True)  # noqa: SIM210
    r = client.post(f"/tools/examenes/demoexam?session={prof}")
    assert r.status_code == 200 and r.json()["ok"]
    # Subir apuntes
    r = client.post(f"/tools/examenes/material?session={prof}",
                    files={"file": ("apuntes.txt", b"Ley de Hooke y tensiones.", "text/plain")})
    assert r.status_code == 200, r.text
    assert r.json()["chars"] > 0
    # Generar examen con IA simulada
    r = client.post(f"/tools/examenes/generar?session={prof}", json={"instrucciones": "2 preguntas"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["ok"] is True and data["exam"]["title"]
    # Corregir
    r = client.post(f"/tools/examenes/corregir?session={prof}", json={
        "exam": data["exam"], "answers": {"mc": {"mc1": "a", "mc2": "a"}, "open": {"or1": "La tensión normal es perpendicular."}},
    })
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True
    # Analizar desarrollo
    r = client.post(f"/tools/examenes/analizar?session={prof}", json={
        "problema": "Barra", "solucion": "0.5 mm", "desarrollo": "Aplico Hooke",
    })
    assert r.status_code == 200 and r.json()["ok"]
    assert client.post(f"/tools/examenes/reset?session={prof}").status_code == 200


def test_flujo_lids_cambio_modo_y_ia(client, fake_ia):
    alum = _session(False)
    r = client.get(f"/tools/lids/datos?session={alum}")
    assert r.status_code == 200
    data = r.json()
    assert data["modo"] == "producto"
    assert len(data["preguntas"]) > 0
    # Cambiar a servicio: las preguntas deben cambiar
    r = client.post(f"/tools/lids/modo?session={alum}", json={"modo": "servicio"})
    assert r.status_code == 200
    data_serv = r.json()
    assert data_serv["modo"] == "servicio"
    assert [p["texto"] for p in data_serv["preguntas"]] != [p["texto"] for p in data["preguntas"]]
    # Iniciar, responder, finalizar
    r = client.post(f"/tools/lids/iniciar?session={alum}", json={
        "modo": "servicio", "nombre": "Servicio de reparación", "desc": "Reparación de bicicletas",
    })
    assert r.status_code == 200
    preguntas = r.json()["preguntas"]
    for i, p in enumerate(preguntas):
        client.post(f"/tools/lids/respuesta?session={alum}", json={"indice": i, "valor": 2 + (i % 3)})
    r = client.post(f"/tools/lids/finalizar?session={alum}")
    assert r.status_code == 200
    fin = r.json()
    assert fin["ok"] and fin["scores"]
    # Sugerencias IA
    r = client.post(f"/tools/lids/sugerencias-ia?session={alum}")
    assert r.status_code == 200, r.text
    ia = r.json()
    assert ia["ok"] is True and "<h4>" in ia["html"]
    # Exportar JSON
    r = client.get(f"/tools/lids/exportar?session={alum}")
    assert r.status_code == 200 and r.json()["modo"] == "servicio"
