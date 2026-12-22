"""Cliente JSON de IA — adaptador sobre el servicio configurado en /admin.

Conserva la interfaz que espera `proyectos_evaluate.py` (reintentos por modelo,
cadena de modelos, callback `on_attempt`) pero todas las llamadas salen del
backend usando `ia_base_url`, `ia_api_key` e `ia_model` configurados en /admin.
No hay claves en el navegador ni endpoint externo fijo.
"""

from __future__ import annotations

import time
from typing import Any

from .. import ia_client

AVAILABLE_MODELS = [
    "gemini-flash-latest",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
]
DEFAULT_MODEL = "gemini-3.8-flash"
MAX_RETRIES = 4          # 5 intentos
BASE_DELAY_MS = 2000
TIMEOUT_S = 180

_TRANSIENT = ("503", "429", "UNAVAILABLE", "high demand", "timeout", "timed out")


def _is_transient(msg: str) -> bool:
    m = msg.lower()
    return any(t.lower() in m for t in _TRANSIENT)


def _partes_imagenes(images: list[dict[str, str]] | None) -> list[dict]:
    partes: list[dict] = []
    for img in images or []:
        data = img.get("base64") or img.get("data") or ""
        mime = img.get("mimeType") or img.get("mime_type") or "image/jpeg"
        partes.append({"inlineData": {"data": data, "mimeType": mime}})
    return partes


def _llamar_modelo(model: str, prompt: str, schema: dict[str, Any],
                   images: list[dict[str, str]] | None = None,
                   timeout_s: int = TIMEOUT_S) -> dict[str, Any]:
    data = ia_client.generar_texto_sync(
        prompt,
        partes_extra=_partes_imagenes(images),
        modelos=[model],
        response_schema=schema,
        json_mode=True,
        timeout=timeout_s,
        intentos=1,
        retraso=0,
    )
    texto = ia_client._texto_desde_respuesta(data)
    if not texto:
        raise RuntimeError("Respuesta vacía")
    obj = ia_client._parsear_json_de_texto(texto)
    if obj is None:
        raise RuntimeError("UNAVAILABLE: la IA devolvió un JSON inválido")
    return obj


def generate_json(api_key: str, model: str, prompt: str,
                  schema: dict[str, Any], images: list[dict[str, str]] | None = None,
                  timeout_s: int = TIMEOUT_S) -> dict[str, Any]:
    """Una llamada (sin reintentos) al modelo indicado usando la IA de /admin."""
    return _llamar_modelo(model, prompt, schema, images, timeout_s)


def generate_json_with_retry(api_key: str, model: str, prompt: str,
                             schema: dict[str, Any],
                             images: list[dict[str, str]] | None = None,
                             on_attempt=None) -> dict[str, Any]:
    """Reintentos dentro de un modelo."""
    last_error = "sin error"
    for intento in range(MAX_RETRIES + 1):
        if on_attempt:
            on_attempt(model, intento + 1, MAX_RETRIES + 1)
        try:
            return generate_json(api_key, model, prompt, schema, images)
        except Exception as e:
            last_error = f"{type(e).__name__}: {e}"
            if not _is_transient(last_error) or intento >= MAX_RETRIES:
                raise
            time.sleep((BASE_DELAY_MS * (2 ** intento)) / 1000.0)
    raise RuntimeError(last_error)


class JsonFallbackClient:
    """Recorre los modelos configurados en /admin empezando por el último que funcionó."""

    def __init__(self, api_key: str = "", models: list[str] | None = None):
        self.api_key = api_key
        try:
            configurados = ia_client.modelos_configurados()
        except Exception:
            configurados = []
        self.models = configurados or models or AVAILABLE_MODELS
        if not self.models:
            raise ValueError("La cadena de modelos está vacía")
        self.index = 0
        self.last_model = self.models[0]

    def generate_json(self, prompt: str, schema: dict[str, Any],
                      images: list[dict[str, str]] | None = None,
                      on_attempt=None) -> dict[str, Any]:
        last_error: Exception | None = None
        for offset in range(len(self.models)):
            i = (self.index + offset) % len(self.models)
            model = self.models[i]
            try:
                result = generate_json_with_retry(self.api_key, model, prompt, schema, images, on_attempt)
                self.index = i
                self.last_model = model
                return result
            except Exception as e:
                last_error = e
        raise last_error or RuntimeError("Todos los modelos fallaron.")


def build_chain(selected: str) -> list[str]:
    return [selected] + [m for m in AVAILABLE_MODELS if m != selected]
