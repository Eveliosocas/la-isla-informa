"""Crea la imagen de cada publicación a partir de las plantillas de la marca."""

from __future__ import annotations

import base64
import html
from pathlib import Path

from playwright.sync_api import sync_playwright

from .ajustes import PLANTILLAS, RAIZ, REELS_NOTICIAS, ahora_local
from .textos import islas_de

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
    destacadas = set(islas_de(isla_destacada))  # puede haber varias («Gran Canaria y Lanzarote»)
    for nombre, x, y, r in ISLAS:
        if nombre in destacadas:
            puntos.append(f'<circle cx="{x}" cy="{y}" r="{r + 4}" fill="#FFFFFF" stroke="{AMARILLO}" stroke-width="5"/>')
        else:
            # Con una isla destacada, las demás van en un azul claro para que resalte.
            color = "#5C86A8" if destacadas else AMARILLO
            puntos.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}"/>')
    return (
        f'<svg width="{ancho}" height="{alto}" viewBox="0 0 420 200" aria-hidden="true">'
        + "".join(puntos)
        + "</svg>"
    )


def _foto(publicacion: dict) -> dict:
    """Valores de plantilla para la foto oficial, si la hay."""
    ruta = RAIZ / publicacion["foto"] if publicacion.get("foto") else None
    if not ruta or not ruta.exists():
        return {"CLASE_FOTO": "", "FOTO_ESTILO": "", "CREDITO": ""}
    datos = base64.b64encode(ruta.read_bytes()).decode()
    return {
        "CLASE_FOTO": "con-foto",
        "FOTO_ESTILO": f"background-image: url('data:image/jpeg;base64,{datos}')",
        "CREDITO": html.escape(f"Foto: {publicacion.get('credito_foto', '')}"),
    }


def _etiqueta(publicacion: dict, defecto: str = "ÚLTIMA HORA") -> dict:
    """Texto y color de la etiqueta de arriba (los avisos de AEMET llevan el color de su nivel)."""
    if publicacion.get("etiqueta"):
        texto = html.escape(publicacion["etiqueta"])
    else:
        texto = "ÚLTIMA HORA" if publicacion.get("tipo") == "ultima_hora" else defecto
    fondo = publicacion.get("color_etiqueta")
    letra = publicacion.get("color_texto_etiqueta", "#0B3A5B")
    return {"ETIQUETA": texto, "ESTILO_ETIQUETA": f"background: {fondo}; color: {letra}" if fondo else ""}


def _tam_titular(titular: str, base: int, minimo: int) -> int:
    # Titulares largos, letra más pequeña para que quepan.
    exceso = max(0, len(titular) - 45)
    return max(minimo, base - exceso)


def rellenar(publicacion: dict) -> str:
    tipo = publicacion.get("plantilla") or publicacion.get("tipo", "noticia")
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
        **_etiqueta(publicacion),
        **_foto(publicacion),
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


# --- Formato vertical: historias y Reels ------------------------------------------------

import re
import subprocess
import tempfile


def _frases(publicacion: dict) -> list[str]:
    """Las frases del texto, sin la línea de fuente, agrupadas en bloques cortos para el Reel."""
    texto = publicacion["texto_publicacion"].split("Fuente:")[0]
    frases = [f.strip() for f in re.split(r"(?<=[.!?])\s+", texto) if len(f.strip()) > 3]
    bloques, actual = [], ""
    for f in frases:
        if actual and len(actual) + len(f) > 150:
            bloques.append(actual)
            actual = f
        else:
            actual = f"{actual} {f}".strip()
    if actual:
        bloques.append(actual)
    return bloques[:3] or [publicacion["resumen"]]


def rellenar_vertical(publicacion: dict, titular: bool = True, texto: str | None = None, mapa: bool = True) -> str:
    plantilla = (PLANTILLAS / "vertical.html").read_text(encoding="utf-8")
    t = publicacion["titular"]
    texto = publicacion["resumen"] if texto is None else texto
    valores = {
        "TITULAR": html.escape(t),
        "TEXTO": html.escape(texto),
        "FUENTE": html.escape(publicacion["fuente_principal"]),
        "ISLA": html.escape(publicacion["isla"]),
        **_etiqueta(publicacion, html.escape(publicacion["isla"])),
        "LOGO_PEQUENO": logo(130),
        "MAPA": logo(560, publicacion["isla"]),
        "TAM": str(_tam_titular(t, 92, 68)),
        "TAM_TEXTO": "46" if titular else "56",
        "CLASE_TITULAR": "" if titular else "oculto",
        "CLASE_TEXTO": "" if texto else "oculto",
        "CLASE_MAPA": "" if mapa else "oculto",
        **_foto(publicacion),
    }
    for clave, valor in valores.items():
        plantilla = plantilla.replace("{{" + clave + "}}", valor)
    return plantilla


def _captura(pagina, contenido: str, destino: Path) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    pagina.set_content(contenido, wait_until="networkidle")
    pagina.screenshot(path=str(destino), type="png")


SEGUNDOS_POR_DIAPOSITIVA = 4.5
FUNDIDO = 0.6


def crear_verticales(publicaciones: list[tuple[dict, Path, Path]]) -> None:
    """Para cada (publicación, png de la historia, mp4 del Reel) crea ambos archivos.
    El Reel solo si REELS_NOTICIAS está activado; si no, solo la historia."""
    if not publicaciones:
        return
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        pagina = navegador.new_page(viewport={"width": 1080, "height": 1920})
        for publicacion, historia, reel in publicaciones:
            _captura(pagina, rellenar_vertical(publicacion), historia)
            if not REELS_NOTICIAS:
                continue
            with tempfile.TemporaryDirectory() as tmp:
                diapositivas = [rellenar_vertical(publicacion, texto="")]  # 1: titular y mapa
                diapositivas += [rellenar_vertical(publicacion, titular=False, texto=b, mapa=False)
                                 for b in _frases(publicacion)]               # 2-4: lo que pasó
                diapositivas.append(rellenar_vertical(publicacion, titular=False,
                                                      texto="Síguenos en @laislainforma para más noticias verificadas de Canarias"))
                cuadros = []
                for i, contenido in enumerate(diapositivas):
                    cuadro = Path(tmp) / f"{i}.png"
                    _captura(pagina, contenido, cuadro)
                    cuadros.append(cuadro)
                montar_video(cuadros, reel)
        navegador.close()


def montar_video(cuadros: list[Path], destino: Path) -> None:
    """Une las diapositivas con fundidos en un MP4 vertical apto para Reels (con pista de audio muda)."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    d = SEGUNDOS_POR_DIAPOSITIVA
    entradas = []
    for c in cuadros:
        entradas += ["-loop", "1", "-t", str(d), "-i", str(c)]
    n = len(cuadros)
    total = n * d - (n - 1) * FUNDIDO
    filtros = [f"[{i}:v]scale=1080:1920,setsar=1,fps=30,format=yuv420p[v{i}]" for i in range(n)]
    previo = "v0"
    for i in range(1, n):
        filtros.append(f"[{previo}][v{i}]xfade=transition=fade:duration={FUNDIDO}:offset={i * (d - FUNDIDO):.2f}[x{i}]")
        previo = f"x{i}"
    # Sintonías propias (herramientas/componer_musica.py); cada Reel toma una según su nombre.
    pistas = sorted((PLANTILLAS.parent / "musica").glob("*.mp3"))
    musica = pistas[sum(destino.stem.encode()) % len(pistas)] if pistas else None
    if musica:
        audio = ["-stream_loop", "-1", "-i", str(musica)]
        mapa_audio = [f"{n}:a", "-af", f"volume=0.35,afade=t=out:st={total - 1.5:.2f}:d=1.5"]
    else:  # Instagram prefiere vídeos con pista de audio: se añade una silenciosa
        audio = ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
        mapa_audio = [f"{n}:a"]
    comando = [
        "ffmpeg", "-y", "-loglevel", "error", *entradas, *audio,
        "-filter_complex", ";".join(filtros), "-map", f"[{previo}]", "-map", *mapa_audio,
        "-t", f"{total:.2f}", "-c:v", "libx264", "-profile:v", "high", "-pix_fmt", "yuv420p",
        "-r", "30", "-b:v", "5M", "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
        "-movflags", "+faststart", str(destino),
    ]
    subprocess.run(comando, check=True)
