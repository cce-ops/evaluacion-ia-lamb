"""Lógica de la Rueda LIDS: puntuaciones, prioridades, sugerencias e IA.

Todas las llamadas a IA salen del backend con las credenciales configuradas en
`/admin` (`ia_base_url`, `ia_api_key`, `ia_model`) a través de `ia_client`.
El navegador nunca recibe claves de API.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .. import ia_client, settings_store
from ..ia_client import generar_texto
from . import lids_data as D


def preguntas(modo: str) -> list[dict[str, Any]]:
    return D.PREGUNTAS_SERV if modo == "servicio" else D.PREGUNTAS_PROD


def calcular_scores(respuestas: dict[str, int], modo: str) -> dict[str, float]:
    """Media de las 2 preguntas de cada dimensión (1-5)."""
    ps = preguntas(modo)
    scores = {}
    for dim in D.DIMENSIONES:
        idxs = [i for i, p in enumerate(ps) if p["dim"] == dim["id"]]
        vals = [int(respuestas.get(str(i), 0) or 0) for i in idxs]
        scores[dim["id"]] = sum(vals) / len(vals) if vals else 0.0
    return scores


def mapa_preguntas_por_dim(modo: str) -> dict[str, list[int]]:
    m: dict[str, list[int]] = {}
    for i, p in enumerate(preguntas(modo)):
        m.setdefault(p["dim"], []).append(i)
    return m


def resumen(scores: dict[str, float], nombre: str = "", modo: str = "producto") -> dict[str, Any]:
    media = sum(scores.values()) / len(D.DIMENSIONES)
    peor = sorted(D.DIMENSIONES, key=lambda d: scores.get(d["id"], 0))[0]
    return {
        "media": round(media, 2),
        "peor_id": peor["id"], "peor_nombre": peor["nombre"],
        "peor_nota": round(scores.get(peor["id"], 0), 2),
        "nombre": nombre, "modo": modo,
    }


def sugerencias_locales(scores: dict[str, float]) -> list[dict[str, Any]]:
    """Top 2 dimensiones con peor puntuación y sus 3 consejos."""
    orden = sorted(D.DIMENSIONES, key=lambda d: scores.get(d["id"], 0))
    out = []
    for d in orden[:2]:
        out.append({
            "id": d["id"], "nombre": d["nombre"],
            "nota": round(scores.get(d["id"], 0), 2),
            "consejos": D.SUGERENCIAS_LOCALES.get(d["id"], []),
        })
    return out


def construir_prompt(scores: dict[str, float], nombre: str, desc: str, modo: str) -> str:
    lineas = "\n".join(f"- {d['nombre']}: {scores.get(d['id'], 0):.1f}/5" for d in D.DIMENSIONES)
    if nombre or desc:
        ctx = f"Producto/servicio diseñado: \"{nombre or 'sin nombre'}\"\n" + (f"Descripción: {desc}\n" if desc else "")
    else:
        ctx = "Producto/servicio diseñado: no especificado (consejos genéricos).\n"
    return (
        "Eres experto en ecodiseño que explica claro a estudiantes de diseño.\n" + ctx +
        "Puntuaciones LIDS:\n" + lineas +
        "\nFORMATO OBLIGATORIO:\n"
        "## [Nombre dimensión] (nota/5)\n"
        "• Acción concreta específica para ESTO (cada tecnicismo aclarado entre paréntesis con palabras simples)\n"
        "• Otra acción (igual, con aclaración)\n"
        "• Tercera acción (igual)\n"
        "Repite para las 2 puntuaciones más bajas.\n"
        "REGLAS: solo bullet points •, nunca párrafos largos ni lista numerada densa. Cada bullet 1-2 líneas máx. "
        "Cada término técnico lleva explicación corta entre paréntesis. Prohibido **negrita markdown**. "
        "Todo en español, ni una palabra en inglés. Frases completas. Cubre las 2 dimensiones (6 bullets en total). Máximo 180 palabras."
    )


def respuesta_valida(t: str) -> bool:
    if not t or len(t.strip()) < 300:
        return False
    bullets = len(re.findall(r"^[•\-\*]", t, re.M)) + len(re.findall(r"^\d+[.)]\s+\S", t, re.M))
    return bullets >= 3


def render_ia(texto: str) -> str:
    """Convierte el texto markdown-like de la IA a HTML (sin dependencias)."""
    h = texto.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    h = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", h)
    html, en_lista = "", False
    for ln in h.splitlines():
        t = ln.strip()
        if not t:
            if en_lista:
                html += "</ul>"
                en_lista = False
            continue
        head = re.match(r"^#{1,3}\s*(.+)", t)
        if head:
            if en_lista:
                html += "</ul>"
                en_lista = False
            html += "<h4>" + head.group(1) + "</h4>"
            continue
        item = re.match(r"^(?:[•\-\*]|\d+[.)])\s*(.+)", t)
        if item:
            if not en_lista:
                html += "<ul>"
                en_lista = True
            html += "<li>" + item.group(1) + "</li>"
            continue
        if en_lista:
            html += "</ul>"
            en_lista = False
        html += "<p>" + t + "</p>"
    if en_lista:
        html += "</ul>"
    return html


def _modelos_disponibles() -> list[str]:
    """Modelos de IA configurados en /admin (cadena separada por comas)."""
    modelos = (settings_store.get("ia_model") or "").strip()
    return [m.strip() for m in modelos.split(",") if m.strip()] or D.MODELOS_GEMINI


async def generar_sugerencias_ia(scores: dict[str, float], nombre: str, desc: str,
                                 modo: str,
                                 on_progress=None) -> dict[str, Any]:
    """Genera sugerencias con IA usando las credenciales configuradas en /admin.
    Cadena de modelos con 2 intentos, validación de respuesta y reintento con espera.
    No usa BYOK: la clave se lee de los ajustes del servidor."""
    key = settings_store.get("ia_api_key") or ""
    modelos_cfg = _modelos_disponibles()
    base = [modelos_cfg[0]] + [m for m in modelos_cfg if m != modelos_cfg[0]] if modelos_cfg else list(D.MODELOS_GEMINI)
    prompt = construir_prompt(scores, nombre, desc, modo)
    intentos = []
    for i, m in enumerate(base):
        for att in range(1, 3):
            if on_progress:
                on_progress(f"Probando {m} ({i+1}/{len(base)}, intento {att}/2)…")
            try:
                data = await generar_texto(
                    "",  # el prompt va como primera parte
                    partes_extra=[{"text": prompt}],
                    modelos=[m],
                    timeout=60.0,
                    on_progress=on_progress,
                )
                t = ia_client._texto_desde_respuesta(data)
                if not respuesta_valida(t):
                    intentos.append(f"{m}: respuesta pobre ({len(t.strip())} caracteres)")
                    break
                return {"ok": True, "html": render_ia(t), "modelo": m, "intento": att,
                        "reintentos": intentos}
            except Exception as e:
                if att == 1:
                    intentos.append(f"{m}: fallo → reintento")
                    if on_progress:
                        on_progress(f"{m} falló. Reintentando…")
                    continue
                else:
                    intentos.append(f"{m}: {e}")
                    break
    return {"ok": False, "error": f"Fallaron los {len(base)} modelos de IA configurados en /admin.", "intentos": intentos}

