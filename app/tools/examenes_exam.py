"""Generador y corrector de exámenes — portada de src/lib/*.ts.

- prompts (EXAM_SYSTEM_PROMPT, OPEN_GRADING_SYSTEM, ANALYZE_DEV_SYSTEM)
- generación de examen con LLM
- corrección determinista (test, problemas cortos/largos) y con LLM (abiertas)
- "Analizar mi desarrollo"
"""

from __future__ import annotations

import re
from typing import Any

from . import examenes_compare as compare
from .examenes_providers import call_llm_with_fallback, DEFAULT_MODEL

MATERIAL_MAX_CHARS = 80_000

EXAM_SYSTEM_PROMPT = """Eres un profesor de ingeniería que diseña exámenes. Devuelves SIEMPRE un objeto JSON válido (sin markdown, sin comentarios, sin texto fuera del JSON) que respeta EXACTAMENTE el esquema solicitado.

REGLAS:
1. El examen debe cubrir el temario del material proporcionado.
2. Estructura: incluye SOLO las secciones que correspondan a los tipos solicitados por el profesor:
   - "Tipo Test" / "Verdadero o Falso" → section type "multiple_choice" (para V/F usa 2 opciones: Verdadero/Falso).
   - "Definiciones" → section type "open_reasoning" con preguntas que pidan definir un concepto.
   - "Problemas cortos" → section type "short_problem".
   - "Problemas largos" → section type "long_problem".
   Orden si aplica: multiple_choice, open_reasoning, short_problem, long_problem.
3. multiple_choice: preguntas de opción múltiple. Para Tipo Test usa 4 opciones (1 correcta); para V/F usa 2 opciones (Verdadero/Falso). Incluye explanation breve.
4. open_reasoning: 2-3 preguntas de redactar/pensar con rubric (3-5 criterios) y modelAnswer.
5. short_problem: 3-5 problemas cortos con respuesta final numérica/simbólica/vector/matriz/texto. Incluye solution paso a paso.
6. long_problem: 1-2 problemas largos con 3-4 subapartados (a,b,c...). Cada subapartado con respuesta final y solution.
7. Cada pregunta/problema/subapartado lleva "points" (entero). totalPoints = suma de todos los points.
8. Las respuestas (AnswerSpec) deben ser verificables de forma determinista: numérico con tolerancia, vector/matriz elemento a elemento, symbolic con expresión y variables, text solo si no hay alternativa.
9. Usa unidades cuando aplique.
10. Si el temario requiere figuras/diagramas, incluye un campo "svg" con un SVG válido y autocontenido (viewBox, sin scripts) o referencia "imageIndex". Campos opcionales.
11. Idioma español. NO añadas campos extra. NO omitas campos. Respeta el esquema.

ESQUEMA JSON:
{
  "title": "string", "subject": "string", "totalPoints": number,
  "sections": [
    { "type": "multiple_choice", "points": number, "questions": [ { "id": "mc1", "statement": "...", "options": [{"id":"a","text":"..."}], "correctOptionId": "a", "explanation": "...", "points": 2 } ] },
    { "type": "open_reasoning", "points": number, "questions": [ { "id": "or1", "statement": "...", "rubric": ["..."], "modelAnswer": "...", "points": 5 } ] },
    { "type": "short_problem", "points": number, "problems": [ { "id": "sp1", "statement": "...", "answer": {"kind":"numeric","value":1.23,"units":"m","tolerance":{"mode":"relative","value":0.01}}, "solution": "...", "points": 3 } ] },
    { "type": "long_problem", "points": number, "problems": [ { "id": "lp1", "statement": "...", "subparts": [ { "id":"a", "statement":"...", "answer":{}, "solution":"...", "points":2 } ] } ] }
  ]
}

Devuelve SOLO el JSON."""

OPEN_GRADING_SYSTEM = (
    "Eres un corrector de exámenes de ingeniería. Dada una pregunta abierta, su rúbrica y la respuesta modelo, "
    'evalúa la respuesta del alumno y devuelve JSON: {"score": number, "maxScore": number, "feedback": "string", '
    '"missing": ["..."]}. Score entre 0 y maxScore. Sé justo y conciso. Devuelve SOLO JSON.'
)

ANALYZE_DEV_SYSTEM = (
    "Eres un tutor de ingeniería. El alumno envió su desarrollo/procedimiento para un problema. "
    "Diagnostica el error (si lo hay) y sugiere corrección, sin dar la solución completa si no es necesario. "
    'Responde en español, conciso. JSON: {"diagnosis": "string", "suggestions": ["..."]}. Devuelve SOLO JSON.'
)


def build_exam_prompt(material: str, nombre_archivo: str, instrucciones: str = "") -> str:
    bloque = f"\n=== INSTRUCCIONES DEL PROFESOR ===\n{instrucciones.strip()}\n=== FIN ===\n" if instrucciones and instrucciones.strip() else ""
    return (f"Material extraído de \"{nombre_archivo}\".\n{bloque}\n=== MATERIAL ===\n"
            f"{material[:MATERIAL_MAX_CHARS]}\n=== FIN ===\n\nGenera el examen JSON.")


def extract_material(file_name: str, data: bytes) -> str:
    """Extrae texto de apuntes PDF/DOCX/MD/TXT reutilizando el módulo de ProjectJudge."""
    try:
        from . import extract
    except Exception:
        try:
            from app.tools import extract  # type: ignore
        except Exception:
            extract = None
    if extract is not None:
        doc = extract.extract_document(file_name, data)
        return doc["text"]
    # Fallo mínimo
    if file_name.lower().endswith((".md", ".txt")):
        return data.decode("utf-8", errors="replace")
    raise RuntimeError("No se pudo extraer texto del archivo.")


# ---------------------------------------------------------------------------
# Normalización y corrección
# ---------------------------------------------------------------------------

def normalize_exam(exam: dict[str, Any]) -> dict[str, Any]:
    for sec in exam.get("sections", []):
        t = sec.get("type")
        if t == "multiple_choice":
            for q in sec.get("questions", []):
                q["points"] = q.get("points") or 1
        elif t == "open_reasoning":
            for q in sec.get("questions", []):
                q["points"] = q.get("points") or 1
        elif t == "short_problem":
            for p in sec.get("problems", []):
                p["points"] = p.get("points") or 1
        elif t == "long_problem":
            for p in sec.get("problems", []):
                for sp in p.get("subparts", []):
                    sp["points"] = sp.get("points") or 1
    exam["totalPoints"] = compute_total_points(exam)
    return exam


def compute_total_points(exam: dict[str, Any]) -> int:
    total = 0
    for sec in exam.get("sections", []):
        t = sec.get("type")
        if t == "multiple_choice":
            total += sum(q.get("points", 0) for q in sec.get("questions", []))
        elif t == "open_reasoning":
            total += sum(q.get("points", 0) for q in sec.get("questions", []))
        elif t == "short_problem":
            total += sum(p.get("points", 0) for p in sec.get("problems", []))
        elif t == "long_problem":
            total += sum(sp.get("points", 0) for p in sec.get("problems", []) for sp in p.get("subparts", []))
    return total or exam.get("totalPoints", 0) or 0


def grade_open_question(q: dict[str, Any], answer_text: str, api_key: str, model: str) -> dict[str, Any]:
    user = (f"Pregunta: {q.get('statement','')}\nRúbrica: {'; '.join(q.get('rubric', []))}\n"
            f"Respuesta modelo: {q.get('modelAnswer','')}\nRespuesta alumno: {answer_text or '(vacía)'}\n"
            f"Max puntos: {q.get('points', 1)}")
    try:
        r = call_llm_with_fallback(api_key, model, OPEN_GRADING_SYSTEM, user)
        score = max(0, min(float(q.get("points", 1)), float(r.get("score") or 0)))
        return {"score": score, "feedback": str(r.get("feedback") or ""),
                "missing": r.get("missing") if isinstance(r.get("missing"), list) else []}
    except Exception as e:
        return {"score": 0, "feedback": f"Error al corregir con LLM: {e}", "missing": []}


def analyze_development(problem_statement: str, correct_solution: str, procedure: str,
                        api_key: str, model: str) -> dict[str, Any]:
    user = (f"Problema: {problem_statement}\nSolución correcta (resumen): {correct_solution}\n"
            f"Desarrollo del alumno: {procedure}")
    try:
        r = call_llm_with_fallback(api_key, model, ANALYZE_DEV_SYSTEM, user)
        return {"diagnosis": str(r.get("diagnosis") or ""),
                "suggestions": r.get("suggestions") if isinstance(r.get("suggestions"), list) else []}
    except Exception as e:
        return {"diagnosis": f"Error: {e}", "suggestions": []}


def grade_exam(exam: dict[str, Any], answers: dict[str, Any],
               api_key: str = "", model: str = DEFAULT_MODEL) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    total_score = 0.0
    total_points = compute_total_points(exam)
    llm = bool(api_key)

    for sec in exam.get("sections", []):
        t = sec.get("type")
        if t == "multiple_choice":
            for q in sec.get("questions", []):
                pts = q.get("points", 1)
                ok = answers.get("mc", {}).get(q["id"]) == q.get("correctOptionId")
                score = pts if ok else 0
                total_score += score
                opcion = next((o.get("text", "") for o in q.get("options", []) if o.get("id") == q.get("correctOptionId")), "")
                items.append({
                    "id": q["id"], "sectionType": t, "label": f"Test: {q.get('statement','')[:60]}",
                    "score": score, "points": pts, "isCorrect": ok,
                    "feedback": "Correcto." if ok else f"Incorrecto. La opción correcta era {q.get('correctOptionId')}.",
                    "correctSolution": f"{q.get('correctOptionId')}. {opcion}\n{q.get('explanation','')}",
                })
        elif t == "open_reasoning":
            for q in sec.get("questions", []):
                if llm:
                    r = grade_open_question(q, answers.get("open", {}).get(q["id"], ""), api_key, model)
                    score, feedback, missing = r["score"], r["feedback"], r["missing"]
                else:
                    score, feedback, missing = 0, "Sin LLM configurado: no se puede corregir automáticamente.", []
                total_score += score
                items.append({
                    "id": q["id"], "sectionType": t, "label": f"Redacción: {q.get('statement','')[:60]}",
                    "score": score, "points": q.get("points", 1),
                    "isCorrect": score >= q.get("points", 1) * 0.9,
                    "feedback": feedback + (f"\nFalta: {', '.join(missing)}" if missing else ""),
                    "correctSolution": q.get("modelAnswer", ""),
                })
        elif t == "short_problem":
            for p in sec.get("problems", []):
                r = compare.compare_answer(p.get("answer", {}), answers.get("short", {}).get(p["id"], ""))
                score = p.get("points", 1) if r["ok"] else 0
                total_score += score
                items.append({
                    "id": p["id"], "sectionType": t, "label": f"Problema corto: {p.get('statement','')[:60]}",
                    "score": score, "points": p.get("points", 1), "isCorrect": r["ok"],
                    "feedback": r["detail"], "correctSolution": p.get("solution", ""),
                })
        elif t == "long_problem":
            for prob in sec.get("problems", []):
                for sp in prob.get("subparts", []):
                    raw = answers.get("long", {}).get(prob["id"], {}).get(sp["id"], "")
                    r = compare.compare_answer(sp.get("answer", {}), raw)
                    score = sp.get("points", 1) if r["ok"] else 0
                    total_score += score
                    items.append({
                        "id": f"{prob['id']}-{sp['id']}", "sectionType": t,
                        "label": f"Problema largo {prob['id']} ({sp['id']}): {sp.get('statement','')[:50]}",
                        "score": score, "points": sp.get("points", 1), "isCorrect": r["ok"],
                        "feedback": r["detail"], "correctSolution": sp.get("solution", ""),
                    })
    return {"totalScore": round(total_score, 2), "totalPoints": total_points, "items": items}


def generate_exam(material: str, nombre_archivo: str, instrucciones: str,
                  api_key: str, model: str,
                  on_attempt=None) -> dict[str, Any]:
    prompt = build_exam_prompt(material, nombre_archivo, instrucciones)
    result = call_llm_with_fallback(api_key, model, EXAM_SYSTEM_PROMPT, prompt, on_attempt=on_attempt)
    exam = result if isinstance(result, dict) else {}
    exam = normalize_exam(exam)
    exam.setdefault("title", "Examen generado")
    exam.setdefault("subject", "")
    exam.setdefault("sections", [])
    return exam
