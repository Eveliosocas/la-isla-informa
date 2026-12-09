"""Fotos reales solo de fuentes que permiten reutilizarlas.

Hoy la única es el Gobierno de Canarias: su aviso legal autoriza reproducir el contenido de su
web «siempre que se cite la fuente, salvo que se indique lo contrario». Por eso:
- Solo se usan fotos de noticias publicadas en su propia web (no de periódicos).
- Si la página indica cualquier restricción o atribuye la foto a otro (agencia, cedida…), no se usa.
- Siempre se cita: «Foto: Gobierno de Canarias» en la imagen y en el texto.
Si no hay foto con permiso claro, se usa la plantilla de siempre.
"""

from __future__ import annotations

import html
import re
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

from .fuentes import AGENTE

# Dominio → nombre para el crédito.
PERMITIDAS = {
    "www3.gobiernodecanarias.org": "Gobierno de Canarias",
    "www.gobiernodecanarias.org": "Gobierno de Canarias",
}

# Señales de que la foto no es del organismo o tiene restricciones: entonces no se usa.
RESTRICCIONES = [
    "autorización previa", "prohibida su reproducción", "prohibida la reproducción",
    "todos los derechos reservados", "foto cedida", "imagen cedida", "foto: efe",
    "europa press", "foto: archivo", "getty", "shutterstock", "istock",
]


def _og_image(pagina: str, base: str) -> str | None:
    for patron in (r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)',
                   r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image'):
        m = re.search(patron, pagina, re.I)
        if m:
            return urljoin(base, html.unescape(m.group(1)))
    return None


def buscar_foto(enlaces: list[str], destino: Path) -> str | None:
    """Descarga la foto de la primera noticia oficial con permiso claro. Devuelve el crédito o None."""
    for enlace in enlaces:
        credito = PERMITIDAS.get(urlparse(enlace).netloc)
        if not credito:
            continue
        try:
            pagina = requests.get(enlace, headers={"User-Agent": AGENTE}, timeout=20).text
            if any(r in pagina.lower() for r in RESTRICCIONES):
                print(f"  Foto descartada (posible restricción o autor externo): {enlace}")
                continue
            url = _og_image(pagina, enlace)
            if not url or "logo" in url.lower():
                continue
            imagen = requests.get(url, headers={"User-Agent": AGENTE}, timeout=30)
            if not imagen.headers.get("content-type", "").startswith("image/") or len(imagen.content) < 30_000:
                continue  # sin foto real (iconos, imágenes diminutas)
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(imagen.content)
            print(f"  Foto oficial con permiso: {url}")
            return credito
        except requests.RequestException as error:
            print(f"  No se pudo obtener la foto de {enlace}: {error}")
    return None
