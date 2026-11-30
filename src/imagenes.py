"""Crea la imagen de cada publicación a partir de las plantillas de la marca."""

from __future__ import annotations

import html
from pathlib import Path

from playwright.sync_api import sync_playwright

from .ajustes import PLANTILLAS, ahora_local

# Las ocho islas del logo, de oeste a este: (nombre, x, y, radio).
ISLAS = [
    ("El Hierro", 40, 150, 11),
    ("La Palma", 62, 82, 15),
    ("La Gomera", 108, 122, 12),
    ("Tenerife", 160, 104, 27),
    ("Gran Canaria", 240, 132, 22),
    ("Fuerteventura", 322, 96, 22),
    ("Lanzarote", 372, 48, 17),
    ("La Graciosa", 392, 20, 7),
]

AMARILLO = "#F2B705"
NOMBRES = {n for n, *_ in ISLAS}


def logo(ancho: int, isla_destacada: str | None = None) -> str:
    alto = round(ancho * 200 / 420)
    puntos = []
    for nombre, x, y, r in ISLAS:
        if isla_destacada and nombre == isla_destacada:
            puntos.append(f'<circle cx="{x}" cy="{y}" r="{r + 4}" fill="#FFFFFF" stroke="{AMARILLO}" stroke-width="5"/>')
        else:
            # Con una isla destacada, las demás van en un azul claro para que resalte.
            color = "#5C86A8" if isla_destacada in NOMBRES else AMARILLO
            puntos.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}"/>')
    return (
        f'<svg width="{ancho}" height="{alto}" viewBox="0 0 420 200" aria-hidden="true">'
        + "".join(puntos)
        + "</svg>"
    )


def _tam_titular(titular: str, base: int, minimo: int) -> int:
    # Titulares largos, letra más pequeña para que quepan.
    exceso = max(0, len(titular) - 45)
    return max(minimo, base - exceso)


def rellenar(publicacion: dict) -> str:
    tipo = publicacion.get("tipo", "noticia")
    plantilla = (PLANTILLAS / f"{tipo}.html").read_text(encoding="utf-8")
    titular = publicacion["titular"]
    valores = {
        "TITULAR": html.escape(titular),
        "RESUMEN": html.escape(publicacion["resumen"]),
        "FUENTE": html.escape(publicacion["fuente_principal"]),
        "ISLA": html.escape(publicacion["isla"]),
        "HORA": ahora_local().strftime("%H:%M"),
        "LOGO_PEQUENO": logo(120),
        "MAPA": logo(620, publicacion["isla"]),
        "TAM_TITULAR": str(_tam_titular(titular, 62, 48)),
        "TAM_TITULAR_UH": str(_tam_titular(titular, 88, 64)),
    }
    for clave, valor in valores.items():
        plantilla = plantilla.replace("{{" + clave + "}}", valor)
    return plantilla


def crear_imagenes(publicaciones: list[tuple[dict, Path]]) -> None:
    """Genera un PNG de 1080×1350 por cada (publicación, ruta de destino)."""
    if not publicaciones:
        return
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        pagina = navegador.new_page(viewport={"width": 1080, "height": 1350})
        for publicacion, destino in publicaciones:
            destino.parent.mkdir(parents=True, exist_ok=True)
            pagina.set_content(rellenar(publicacion), wait_until="networkidle")
            pagina.screenshot(path=str(destino), type="png")
        navegador.close()
