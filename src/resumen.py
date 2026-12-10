"""Carruseles con las 5 noticias más importantes: uno por la mañana y otro al acabar el día.

- Mañana (al empezar la franja, 8:00): «Lo más importante de la mañana», con las mejores noticias que
  esperan en la cola. Es la primera publicación del día; esas noticias siguen luego en la cola y salen
  también sueltas (como Reel o imagen) a lo largo del día.
- Noche (al acabar la franja, 20:00): «Resumen del día», con lo más importante ya publicado hoy.

No gasta IA: usa los titulares y las imágenes que ya existen. Va en dos pasos porque Instagram
descarga las imágenes de GitHub: primero se crea la portada (y el vigilante la sube), y en la vuelta
siguiente se publica.
"""

from __future__ import annotations

import html
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable

from . import facebook, instagram
from .ajustes import HORA_FIN, HORA_INICIO, PLANTILLAS, PUBLICACIONES, RAIZ, ZONA, ahora, ahora_local, guardar_json, leer_json, url_publica
from .textos import SEGUIR

NOTICIAS = 5
MINIMO = 3
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre"]
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
# Hasta qué minuto de la primera hora esperan las publicaciones normales a que salga el carrusel de la mañana.
ESPERA_MATINAL_MIN = 30


def _activo(variable: str) -> bool:
    return os.environ.get(variable, "si").lower() in ("si", "sí", "true", "1")


def _fecha(dia) -> str:
    return f"{DIAS[dia.weekday()].capitalize()}, {dia.day} de {MESES[dia.month - 1]}"


def _palabras(titular: str) -> set[str]:
    return {w for w in re.findall(r"\w+", titular.lower()) if len(w) > 3}


def _parecidos(a: str, b: str) -> bool:
    pa, pb = _palabras(a), _palabras(b)
    return bool(pa and pb) and len(pa & pb) / min(len(pa), len(pb)) >= 0.6


def _mejores(candidatas: list[dict]) -> list[dict]:
    candidatas = [p for p in candidatas if p.get("imagen") and (RAIZ / p["imagen"]).exists()]
    candidatas.sort(key=lambda p: (p.get("puntuacion", 0), p.get("tipo") == "ultima_hora"), reverse=True)
    elegidas: list[dict] = []
    for p in candidatas:  # sin repetir el mismo tema con otro titular
        if not any(_parecidos(p["titular"], e["titular"]) for e in elegidas):
            elegidas.append(p)
    return elegidas[:NOTICIAS]


def elegir(pendientes: dict, dia) -> list[dict]:
    """Noche: lo publicado hoy."""
    return _mejores([p for p in pendientes.values()
                     if p["estado"] == "publicada"
                     and datetime.fromisoformat(p["publicada"]).astimezone(ZONA).date() == dia])


def elegir_manana(pendientes: dict, dia) -> list[dict]:
    """Mañana: lo que espera en la cola (búsqueda de las 7:00 y lo que quedó de ayer)."""
    return _mejores([p for p in pendientes.values() if p["estado"] == "aprobada"])


@dataclass
class Edicion:
    nombre: str
    archivo_estado: str
    imagen: str
    variable: str
    hora: Callable[[], int]
    elegir: Callable[[dict, object], list[dict]]
    etiqueta: str
    titulo: str
    entrada: str
    cierre: str
    hashtags: str
    pie_izq: str = "✓ Noticias verificadas con su fuente"
    pie_der: str = "Desliza →"


MANANA = Edicion(
    nombre="Carrusel de la mañana", archivo_estado="matinal.json", imagen="matinal.png", variable="CARRUSEL_MANANA",
    hora=lambda: HORA_INICIO, elegir=elegir_manana,
    etiqueta="BUENOS DÍAS", titulo="Lo más importante de la mañana", entrada="☀️ Lo más importante de la mañana",
    cierre="Desliza para ver cada noticia. Todas verificadas y con su fuente. Guárdalo y compártelo.",
    hashtags="#NoticiasCanarias #Canarias #BuenosDías #LaIslaInforma",
)
NOCHE = Edicion(
    nombre="Resumen del día", archivo_estado="resumen.json", imagen="resumen.png", variable="RESUMEN_DIARIO",
    hora=lambda: HORA_FIN, elegir=elegir,
    etiqueta="RESUMEN DEL DÍA", titulo="Lo más importante", entrada="🗞️ Resumen del día",
    cierre="Desliza para ver cada noticia. Todas verificadas y con su fuente.",
    hashtags="#NoticiasCanarias #Canarias #ResumenDelDía #LaIslaInforma",
)


def portada(elegidas: list[dict], dia, destino, edicion: Edicion = NOCHE, fecha: str | None = None) -> None:
    from .imagenes import logo
    from playwright.sync_api import sync_playwright

    largo = sum(len(p["titular"]) for p in elegidas)
    tam = 38 if largo < 260 else 34 if largo < 320 else 30
    contenido = (PLANTILLAS / "resumen.html").read_text(encoding="utf-8")
    titulo_tam = "84" if len(edicion.titulo) < 22 else "64" if len(edicion.titulo) < 50 else "54"
    for clave, valor in {
        "LOGO_PEQUENO": logo(120),
        "ETIQUETA": html.escape(edicion.etiqueta),
        "TITULO": f'<span style="display:block; font-size:{titulo_tam}px; line-height:1.1">{html.escape(edicion.titulo)}</span>',
        "PIE_IZQ": html.escape(edicion.pie_izq),
        "PIE_DER": html.escape(edicion.pie_der),
        "FECHA": html.escape(fecha) if fecha else _fecha(dia),
        "LISTA": "".join(f"<li>{html.escape(p['titular'])}</li>" for p in elegidas),
        "TAM": str(tam),
    }.items():
        contenido = contenido.replace("{{" + clave + "}}", valor)
    destino.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        navegador = pw.chromium.launch()
        pagina = navegador.new_page(viewport={"width": 1080, "height": 1350})
        pagina.set_content(contenido, wait_until="networkidle")
        pagina.screenshot(path=str(destino), type="png")
        navegador.close()


def texto(elegidas: list[dict], dia, red: str, edicion: Edicion = NOCHE) -> str:
    lista = "\n".join(f"{i}. {p['titular']}" for i, p in enumerate(elegidas, 1))
    return (f"{edicion.entrada} · {_fecha(dia)}\n\n{lista}\n\n"
            f"{edicion.cierre}\n\n{SEGUIR[red]}\n\n{edicion.hashtags}")


def matinal_pendiente() -> bool:
    """True mientras el carrusel de la mañana debe salir antes que las publicaciones normales."""
    local = ahora_local()
    if not _activo(MANANA.variable) or local.hour != HORA_INICIO or local.minute >= ESPERA_MATINAL_MIN:
        return False
    estado = leer_json(MANANA.archivo_estado, {})
    return not (estado.get("fecha") == local.date().isoformat()
                and estado.get("estado") in ("publicado", "omitido", "error"))


def publicar_edicion(pendientes: dict, edicion: Edicion) -> None:
    if not _activo(edicion.variable):
        return
    local = ahora_local()
    if not (edicion.hora() <= local.hour < edicion.hora() + 2):
        return
    dia = local.date()
    estado = leer_json(edicion.archivo_estado, {})
    if estado.get("fecha") == dia.isoformat() and estado.get("estado") in ("publicado", "omitido", "error"):
        return

    if estado.get("fecha") != dia.isoformat():
        elegidas = edicion.elegir(pendientes, dia)
        if len(elegidas) < MINIMO:
            print(f"{edicion.nombre}: no hay bastantes noticias.")
            guardar_json(edicion.archivo_estado, {"fecha": dia.isoformat(), "estado": "omitido"})
            return
        destino = PUBLICACIONES / f"{dia:%Y-%m-%d}" / edicion.imagen
        portada(elegidas, dia, destino, edicion)
        guardar_json(edicion.archivo_estado, {
            "fecha": dia.isoformat(), "estado": "preparado", "preparado": ahora().isoformat(),
            "portada": destino.relative_to(RAIZ).as_posix(), "imagenes": [p["imagen"] for p in elegidas],
            "titulares": [p["titular"] for p in elegidas],
        })
        print(f"{edicion.nombre} preparado; se publica en la próxima vuelta, cuando la portada esté en GitHub.")
        return

    # La portada tiene que estar ya subida a GitHub para que Instagram pueda descargarla.
    if ahora() - datetime.fromisoformat(estado["preparado"]) < timedelta(minutes=2):
        return
    elegidas = [{"titular": t} for t in estado["titulares"]]
    urls = [url_publica(RAIZ / r) for r in [estado["portada"], *estado["imagenes"]]]
    try:
        estado["instagram_id"] = instagram.publicar_carrusel(urls, texto(elegidas, dia, "instagram", edicion))
    except Exception as error:
        estado["intentos"] = estado.get("intentos", 0) + 1
        print(f"No se pudo publicar «{edicion.nombre}» en Instagram: {error}")
        if estado["intentos"] >= 3:
            estado["estado"] = "error"
        guardar_json(edicion.archivo_estado, estado)
        return
    estado["estado"] = "publicado"
    try:
        if facebook.activo():
            estado["facebook_id"] = facebook.publicar_album(urls, texto(elegidas, dia, "facebook", edicion))
    except Exception as error:
        print(f"No se pudo publicar «{edicion.nombre}» en Facebook: {error}")
    guardar_json(edicion.archivo_estado, estado)
    print(f"{edicion.nombre} publicado.")


def main(pendientes: dict) -> None:
    for edicion in (MANANA, NOCHE):
        try:
            publicar_edicion(pendientes, edicion)
        except Exception as error:  # un carrusel nunca debe frenar las publicaciones normales
            print(f"No se pudo hacer «{edicion.nombre}»: {error}")
