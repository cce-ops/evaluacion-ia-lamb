"""Procesamiento de presentaciones — portada de src/lib/fileProcessor.ts.

PDF: cada página se renderiza a imagen JPEG (máx 30), escala 2, calidad 0.85.
PPTX: se extraen las imágenes de ppt/media/ ordenadas por nombre (máx 30).
TXT: se extrae texto plano (para rúbricas).
"""

from __future__ import annotations

import base64
import io
import re
import zipfile
from typing import Any

MAX_SLIDES = 30

# Modelos válidos para análisis multimodal (Gemini 3.x + alias)
GEMINI_MODELS = [
    {"id": "gemini-4-hydrogen", "label": "Gemini 4 Hydrogen", "description": "Modelo más reciente"},
    {"id": "gemini-3.8-flash", "label": "Gemini 3.8 Flash", "description": "El más inteligente para tareas complejas y análisis visual", "recommended": True},
    {"id": "gemini-3.6-flash", "label": "Gemini 3.6 Flash", "description": "Equilibrio entre velocidad y capacidades multimodales"},
    {"id": "gemini-3.5-flash-lite", "label": "Gemini 3.5 Flash-Lite", "description": "Ligero y de alta velocidad"},
    {"id": "gemini-3.1-flash-lite", "label": "Gemini 3.1 Flash-Lite", "description": "Alta eficiencia para tareas sencillas"},
]
DEFAULT_MODEL = "gemini-4-hydrogen"
VALID_MODEL_IDS = [m["id"] for m in GEMINI_MODELS]


def is_supported(file_name: str) -> bool:
    n = file_name.lower()
    return n.endswith(".pdf") or n.endswith(".pptx")


def process_pdf(data: bytes) -> list[dict[str, Any]]:
    """Renderiza cada página del PDF a una imagen JPEG en base64."""
    import fitz  # PyMuPDF
    doc = fitz.open(stream=data, filetype="pdf")
    num = min(doc.page_count, MAX_SLIDES)
    slides = []
    for i in range(num):
        page = doc.load_page(i)
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
        img = pix.tobytes("jpeg", jpg_quality=85) if hasattr(pix, "tobytes") else pix.tobytes("jpg")
        slides.append({
            "pageNumber": i + 1,
            "base64": base64.b64encode(img).decode("utf-8"),
            "mimeType": "image/jpeg",
        })
    doc.close()
    return slides


def process_pptx(data: bytes) -> list[dict[str, Any]]:
    """Extrae imágenes de ppt/media/ en orden determinista."""
    slides = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        media = [n for n in z.namelist()
                 if re.match(r"^ppt/media/(image|media)[\w-]*\.(png|jpe?g|gif|bmp)$", n, re.I)]
        media.sort(key=lambda p: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", p)])
        for i, path in enumerate(media[:MAX_SLIDES]):
            blob = z.read(path)
            ext = path.rsplit(".", 1)[-1].lower()
            mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
                    "gif": "image/gif", "bmp": "image/bmp"}.get(ext, "image/png")
            slides.append({
                "pageNumber": i + 1,
                "base64": base64.b64encode(blob).decode("utf-8"),
                "mimeType": mime,
            })
    return slides


def extract_text_from_pdf(data: bytes) -> str:
    """Texto plano de un PDF (para rúbricas), con marcador de página."""
    import fitz
    doc = fitz.open(stream=data, filetype="pdf")
    num = min(doc.page_count, MAX_SLIDES)
    parts = []
    for i in range(num):
        page = doc.load_page(i)
        parts.append(f"[Página {i+1}]\n{page.get_text('text')}\n")
    doc.close()
    return "\n".join(parts).strip()


def process_file(file_name: str, data: bytes) -> list[dict[str, Any]]:
    n = file_name.lower()
    if n.endswith(".pdf"):
        return process_pdf(data)
    if n.endswith(".pptx"):
        return process_pptx(data)
    if n.endswith(".ppt"):
        raise ValueError("Los archivos .ppt (formato antiguo) no son compatibles. Conviértelo a .pptx o .pdf.")
    raise ValueError("Formato no compatible. Sube un archivo .pdf o .pptx")


def read_rubric(file_name: str, data: bytes) -> str:
    if file_name.lower().endswith(".txt"):
        return data.decode("utf-8", errors="replace").strip()
    if file_name.lower().endswith(".pdf"):
        return extract_text_from_pdf(data)
    raise ValueError("Formato no soportado para la rúbrica. Usa TXT o PDF.")
