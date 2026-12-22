"""Cliente de servidor para el servicio de IA de la universidad.

Todas las llamadas a IA salen del backend con las credenciales configuradas en
`/admin` (`ia_base_url`, `ia_api_key`, `ia_model`). El navegador nunca recibe
la clave ni la URL del proveedor: las herramientas llaman a este módulo
del servidor, que se encarga de llamar al proveedor (esquema compatible con
Gemini generateContent).

`ia_model` admite varios modelos separados por comas. Se prueban en orden,
con 2 intentos por modelo.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Any, Callable

import httpx

from . import settings_store

REINTENTOS = 2
RETRASO = 3.0
MAX_OUTPUT_TOKENS = 1200
TIMEOUT = 120.0


class IANotConfigured(RuntimeError):
    """El administrador aún no ha configurado el servicio de IA."""


class IAError(RuntimeError):
    """Fallo al contactar con el servicio de IA o respuesta no aprovechable."""


def configuracion() -> tuple[str, str, list[str]]:
    """Devuelve (base_url, api_key, [modelos]) o lanza IANotConfigured."""
    base = (settings_store.get("ia_base_url") or "").strip().rstrip("/")
    key = (settings_store.get("ia_api_key") or "").strip()
    modelos = [
        m.strip()
        for m in (settings_store.get("ia_model") or "").split(",")
        if m.strip()
    ]
    if not base or not key or not modelos:
        raise IANotConfigured(
            "Servicio de IA no configurado. Contacte con el administrador (/admin)."
        )
    return base, key, modelos


def modelos_configurados() -> list[str]:
    return configuracion()[2]


def _texto_desde_respuesta(data: Any) -> str:
    """Extrae el texto de una respuesta Gemini, OpenAI-compatible o directa."""
    if not isinstance(data, dict):
        return ""
    textos: list[str] = []

    candidatos = data.get("candidates")
    if isinstance(candidatos, list):
        for candidato in candidatos:
            contenido = candidato.get("content") if isinstance(candidato, dict) else None
            partes = contenido.get("parts") if isinstance(contenido, dict) else None
            if isinstance(partes, list):
                for parte in partes:
                    if isinstance(parte, dict) and isinstance(parte.get("text"), str):
                        textos.append(parte["text"])

    if not textos:
        choices = data.get("choices")
        if isinstance(choices, list):
            for choice in choices:
                mensaje = choice.get("message") if isinstance(choice, dict) else None
                contenido = mensaje.get("content") if isinstance(mensaje, dict) else None
                if isinstance(contenido, str):
                    textos.append(contenido)
                elif isinstance(contenido, list):
                    for trozo in contenido:
                        if isinstance(trozo, dict) and isinstance(trozo.get("text"), str):
                            textos.append(trozo["text"])

    if textos:
        return "\n".join(textos).strip()

    for clave in ("texto", "text", "respuesta", "contenido"):
        valor = data.get(clave)
        if isinstance(valor, str) and valor.strip():
            return valor.strip()
    return ""


def _parsear_json_de_texto(texto: str) -> dict | None:
    """Intenta extraer un objeto JSON aunque venga envuelto en markdown."""
    limpio = (texto or "").strip()
    if not limpio:
        return None
    sin_cercas = re.sub(r"^```(?:json)?\s*", "", limpio, flags=re.IGNORECASE)
    sin_cercas = re.sub(r"\s*```$", "", sin_cercas)
    for candidato in (sin_cercas, limpio):
        try:
            obj = json.loads(candidato)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    inicio = limpio.find("{")
    fin = limpio.rfind("}")
    if inicio != -1 and fin > inicio:
        try:
            obj = json.loads(limpio[inicio:fin + 1])
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    return None


def normalizar_respuesta(data: Any) -> dict:
    """Normaliza respuestas heterogéneas a las claves del análisis.

    Devuelve `simulador`, `feedbackIA`, `erroresTypicos`, `datos` y `texto`.
    """
    obj = data if isinstance(data, dict) else {}
    texto = _texto_desde_respuesta(obj)
    datos: dict = {}
    if texto:
        parseado = _parsear_json_de_texto(texto)
        if isinstance(parseado, dict):
            datos = parseado
    if not datos:
        claves_estructuradas = {
            "feedbackIA", "simulador", "erroresTypicos",
            "evaluacion", "correccion", "sugerencias",
        }
        if any(k in obj for k in claves_estructuradas):
            datos = obj

    feedback = datos.get("feedbackIA") or datos.get("feedback") or obj.get("feedbackIA") or ""
    if not feedback:
        if datos.get("evaluacion"):
            feedback = str(datos["evaluacion"])
        elif texto and not datos:
            feedback = texto

    simulador = datos.get("simulador") or obj.get("simulador") or {}
    if not isinstance(simulador, dict):
        simulador = {}

    errores = datos.get("erroresTypicos") or datos.get("errores") or obj.get("erroresTypicos") or []
    if not isinstance(errores, list):
        errores = []

    return {
        "simulador": simulador,
        "feedbackIA": str(feedback),
        "erroresTypicos": errores,
        "datos": datos,
        "texto": texto,
    }


def _normalizar_parte(parte: dict) -> dict:
    """Acepta partes en camelCase o snake_case y las deja en formato Gemini."""
    if not isinstance(parte, dict):
        return parte
    if "inline_data" in parte and "inlineData" not in parte:
        inline = parte.get("inline_data") or {}
        return {
            "inlineData": {
                "mimeType": inline.get("mime_type") or inline.get("mimeType") or "application/pdf",
                "data": inline.get("data", ""),
            }
        }
    if "inlineData" in parte:
        inline = parte.get("inlineData") or {}
        return {
            "inlineData": {
                "mimeType": inline.get("mimeType") or inline.get("mime_type") or "application/pdf",
                "data": inline.get("data", ""),
            }
        }
    return parte


def _construir_payload(
    partes: list[dict],
    *,
    temperature: float,
    max_tokens: int,
    response_schema: dict | None,
    system: str | None,
    json_mode: bool,
) -> dict:
    generation_config: dict[str, Any] = {
        "temperature": temperature,
        "maxOutputTokens": max_tokens,
    }
    if response_schema is not None:
        generation_config["responseMimeType"] = "application/json"
        generation_config["responseSchema"] = response_schema
    elif json_mode:
        generation_config["responseMimeType"] = "application/json"
    payload: dict[str, Any] = {
        "contents": [{"parts": partes}],
        "generationConfig": generation_config,
    }
    if system:
        payload["systemInstruction"] = {"parts": [{"text": system}]}
    return payload


def _url_modelo(base: str, key: str, modelo: str) -> str:
    return f"{base}/models/{modelo}:generateContent?key={key}"


async def _peticion_modelo(
    base: str,
    key: str,
    modelo: str,
    partes: list[dict],
    *,
    temperature: float,
    max_tokens: int,
    response_schema: dict | None,
    timeout: float,
    system: str | None = None,
    json_mode: bool = False,
) -> dict:
    url = _url_modelo(base, key, modelo)
    payload = _construir_payload(
        partes,
        temperature=temperature,
        max_tokens=max_tokens,
        response_schema=response_schema,
        system=system,
        json_mode=json_mode,
    )
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json=payload)
    except httpx.RequestError as e:
        raise IAError(f"No se pudo contactar con el servicio de IA: {str(e)}") from e

    if resp.status_code >= 400:
        raise IAError(
            f"El servicio de IA respondió {resp.status_code}: {resp.text[:200]}"
        )
    try:
        data = resp.json()
    except Exception as e:
        raise IAError("Respuesta inválida del servicio de IA.") from e
    if not isinstance(data, dict):
        raise IAError("Respuesta inválida del servicio de IA.")
    return data


def _peticion_modelo_sync(
    base: str,
    key: str,
    modelo: str,
    partes: list[dict],
    *,
    temperature: float,
    max_tokens: int,
    response_schema: dict | None,
    timeout: float,
    system: str | None = None,
    json_mode: bool = False,
) -> dict:
    url = _url_modelo(base, key, modelo)
    payload = _construir_payload(
        partes,
        temperature=temperature,
        max_tokens=max_tokens,
        response_schema=response_schema,
        system=system,
        json_mode=json_mode,
    )
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, json=payload)
    except httpx.RequestError as e:
        raise IAError(f"No se pudo contactar con el servicio de IA: {str(e)}") from e

    if resp.status_code >= 400:
        raise IAError(
            f"El servicio de IA respondió {resp.status_code}: {resp.text[:200]}"
        )
    try:
        data = resp.json()
    except Exception as e:
        raise IAError("Respuesta inválida del servicio de IA.") from e
    if not isinstance(data, dict):
        raise IAError("Respuesta inválida del servicio de IA.")
    return data


def _partes_con_prompt(prompt: str, partes_extra: list[dict] | None) -> list[dict]:
    partes: list[dict] = []
    if prompt:
        partes.append({"text": prompt})
    for parte in partes_extra or []:
        if isinstance(parte, dict):
            partes.append(_normalizar_parte(parte))
    return partes


async def generar_texto(
    prompt: str,
    *,
    partes_extra: list[dict] | None = None,
    system: str | None = None,
    modelos: list[str] | None = None,
    temperature: float = 0.3,
    max_tokens: int = MAX_OUTPUT_TOKENS,
    response_schema: dict | None = None,
    json_mode: bool = False,
    timeout: float = TIMEOUT,
    on_progress: Callable[[str], Any] | None = None,
) -> dict:
    """Llama al servicio de IA configurado en /admin y devuelve la respuesta cruda.

    Prueba los modelos configurados en orden (o los indicados en `modelos`),
    con `REINTENTOS` intentos por modelo y una espera creciente entre intentos.
    """
    base, key, modelos_cfg = configuracion()
    cadena = [m.strip() for m in (modelos or modelos_cfg) if m and m.strip()]
    if not cadena:
        raise IANotConfigured(
            "Servicio de IA no configurado. Contacte con el administrador (/admin)."
        )

    partes = _partes_con_prompt(prompt, partes_extra)

    ultimo_error: Exception | None = None
    for modelo in cadena:
        for intento in range(REINTENTOS):
            if on_progress:
                try:
                    on_progress(f"Probando {modelo} (intento {intento + 1}/{REINTENTOS})…")
                except Exception:
                    pass
            try:
                return await _peticion_modelo(
                    base, key, modelo, partes,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    response_schema=response_schema,
                    timeout=timeout,
                    system=system,
                    json_mode=json_mode,
                )
            except IAError as e:
                ultimo_error = e
                if intento < REINTENTOS - 1:
                    await asyncio.sleep(RETRASO * (intento + 1))
    if isinstance(ultimo_error, IAError):
        raise ultimo_error
    raise IAError("No se pudo obtener respuesta del servicio de IA.")


def generar_texto_sync(
    prompt: str,
    *,
    partes_extra: list[dict] | None = None,
    system: str | None = None,
    modelos: list[str] | None = None,
    temperature: float = 0.3,
    max_tokens: int = MAX_OUTPUT_TOKENS,
    response_schema: dict | None = None,
    json_mode: bool = False,
    timeout: float = TIMEOUT,
    on_progress: Callable[[str], Any] | None = None,
    intentos: int = REINTENTOS,
    retraso: float = RETRASO,
) -> dict:
    """Versión síncrona de `generar_texto` para herramientas con lógica síncrona."""
    base, key, modelos_cfg = configuracion()
    cadena = [m.strip() for m in (modelos or modelos_cfg) if m and m.strip()]
    if not cadena:
        raise IANotConfigured(
            "Servicio de IA no configurado. Contacte con el administrador (/admin)."
        )

    partes = _partes_con_prompt(prompt, partes_extra)

    ultimo_error: Exception | None = None
    for modelo in cadena:
        for intento in range(max(1, intentos)):
            if on_progress:
                try:
                    on_progress(f"Probando {modelo} (intento {intento + 1}/{intentos})…")
                except Exception:
                    pass
            try:
                return _peticion_modelo_sync(
                    base, key, modelo, partes,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    response_schema=response_schema,
                    timeout=timeout,
                    system=system,
                    json_mode=json_mode,
                )
            except IAError as e:
                ultimo_error = e
                if intento < intentos - 1:
                    time.sleep(retraso * (intento + 1))
    if isinstance(ultimo_error, IAError):
        raise ultimo_error
    raise IAError("No se pudo obtener respuesta del servicio de IA.")
