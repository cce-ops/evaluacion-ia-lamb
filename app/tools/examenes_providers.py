"""Cliente de IA para el generador de exámenes.

Todas las llamadas salen del backend usando el servicio configurado en /admin
(`ia_base_url`, `ia_api_key`, `ia_model`). Mantiene la interfaz que espera
`examenes_exam.py`: cadena de modelos con reintentos y parseo flexible de JSON.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Callable

from .. import ia_client

MODELS_ORDER = ["gemini-flash-latest", "gemini-3.8-flash", "gemini-3.6-flash",
                "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
DEFAULT_MODEL = "gemini-flash-latest"
INTENTOS = 2
DELAY = 2.0
TIMEOUT_MS = 180000


def model_queue(preferred: str) -> list[str]:
    try:
        configurados = ia_client.modelos_configurados()
    except Exception:
        configurados = []
    if configurados:
        if preferred in configurados:
            i = configurados.index(preferred)
            return configurados[i:] + configurados[:i]
        return list(configurados)
    if preferred not in MODELS_ORDER:
        return list(MODELS_ORDER)
    i = MODELS_ORDER.index(preferred)
    return MODELS_ORDER[i:] + MODELS_ORDER[:i]


def parse_json_loose(text: str, json_mode: bool = True) -> Any:
    s = re.sub(r"```json\s*", "", text, flags=re.I).replace("```", "").strip()
    try:
        return json.loads(s)
    except Exception:
        pass
    i, f = s.find("{"), s.rfind("}")
    if i != -1 and f > i:
        try:
            return json.loads(s[i:f + 1])
        except Exception:
            pass
    a0, a1 = s.find("["), s.rfind("]")
    if a0 != -1 and a1 > a0:
        try:
            return json.loads(s[a0:a1 + 1])
        except Exception:
            pass
    if json_mode:
        raise ValueError("La respuesta no es JSON válido.")
    return text


def call_llm(api_key: str, model: str, system: str, user: str,
             json_mode: bool = True, max_output_tokens: int = 16384) -> Any:
    """Una llamada al modelo indicado usando la configuración de /admin."""
    data = ia_client.generar_texto_sync(
        user,
        system=system,
        modelos=[model],
        json_mode=json_mode,
        max_tokens=max_output_tokens,
        timeout=TIMEOUT_MS / 1000,
        intentos=1,
        retraso=0,
    )
    text = ia_client._texto_desde_respuesta(data)
    if not text:
        raise RuntimeError("Sin respuesta del modelo.")
    return parse_json_loose(text, json_mode)


def call_llm_with_fallback(api_key: str, model: str, system: str, user: str,
                           json_mode: bool = True,
                           on_attempt: Callable | None = None) -> Any:
    ultimo = "sin intentos"
    for m in model_queue(model):
        for i in range(INTENTOS):
            if on_attempt:
                on_attempt(f"Intentando {m} (intento {i + 1}/{INTENTOS})…")
            try:
                res = call_llm(api_key, m, system, user, json_mode)
                if on_attempt:
                    on_attempt(f"OK con {m}.")
                return res
            except Exception as e:
                msg = f"{type(e).__name__}: {e}"
                ultimo = f"[{m}] {msg}"
                if on_attempt:
                    on_attempt(f"Fallo {m}: {msg}")
                if re.search(r"api[\s_-]?key|401|403|no configurado", msg, re.I):
                    raise RuntimeError(
                        "Servicio de IA no disponible o sin permisos. Revisa la configuración en /admin."
                    ) from e
                if i < INTENTOS - 1:
                    time.sleep(DELAY)
    raise RuntimeError(f"Todos los modelos fallaron. Último error: {ultimo}")
