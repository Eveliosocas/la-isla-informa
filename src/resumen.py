"""Resumen del día: al acabar la franja de publicación, un carrusel con las 5 noticias más importantes.

No gasta IA: usa los titulares y las imágenes que ya se publicaron. Va en dos pasos porque Instagram
descarga las imágenes de GitHub: primero se crea la portada (y el vigilante la sube), y en la vuelta
siguiente se publica.
"""

from __future__ import annotations

import html
import re
import os
from datetime import datetime, timedelta

from . import facebook, instagram
from .ajustes import HORA_FIN, PLANTILLAS, PUBLICACIONES, RAIZ, ZONA, ahora, ahora_local, guardar_json, leer_json, url_publica
from .textos import SEGUIR

ACTIVO = os.environ.get("RESUMEN_DIARIO", "si").lower() in ("si", "sí", "true", "1")
NOTICIAS = 5
MINIMO = 3
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre"]
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
ETIQUETAS = "#NoticiasCanarias #Canarias #ResumenDelDía #LaIslaInforma"


def _fecha(dia) -> str:
    return f"{DIAS[dia.weekday()].capitalize()}, {dia.day} de {MESES[dia.month - 1]}"


def elegir(pendientes: dict, dia) -> list[dict]:
    hoy = [p for p in pendientes.values()
           if p["estado"] == "publicada" and p.get("imagen") and (RAIZ / p["imagen"]).exists()
           and datetime.fromisoformat(p["publicada"]).astimezone(ZONA).date() == dia]
    hoy.sort(key=lambda p: (p.get("puntuacion", 0), p.get("tipo") == "ultima_hora"), reverse=True)
    elegidas: list[dict] = []
    for p in hoy:  # sin repetir el mismo tema con otro titular
        if not any(_parecidos(p["titular"], e["titular"]) for e in elegidas):
            elegidas.append(p)
    return elegidas[:NOTICIAS]


def _palabras(titular: str) -> set[str]:
    return {w for w in re.findall(r"\w+", titular.lower()) if len(w) > 3}


def _parecidos(a: str, b: str) -> bool:
    pa, pb = _palabras(a), _palabras(b)
    return bool(pa and pb) and len(pa & pb) / min(len(pa), len(pb)) >= 0.6


def portada(elegidas: list[dict], dia, destino) -> None:
    from .imagenes import logo
    from playwright.sync_api import sync_playwright

    largo = sum(len(p["titular"]) for p in elegidas)
    tam = 38 if largo < 260 else 34 if largo < 320 else 30
    contenido = (PLANTILLAS / "resumen.html").read_text(encoding="utf-8")
    for clave, valor in {
        "LOGO_PEQUENO": logo(120),
        "FECHA": _fecha(dia),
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


def texto(elegidas: list[dict], dia, red: str) -> str:
    lista = "\n".join(f"{i}. {p['titular']}" for i, p in enumerate(elegidas, 1))
    return (f"🗞️ Resumen del día · {_fecha(dia)}\n\n{lista}\n\n"
            f"Desliza para ver cada noticia. Todas verificadas y con su fuente.\n\n{SEGUIR[red]}\n\n{ETIQUETAS}")


def main(pendientes: dict) -> None:
    if not ACTIVO:
        return
    local = ahora_local()
    if not (HORA_FIN <= local.hour < HORA_FIN + 2):
        return
    dia = local.date()
    estado = leer_json("resumen.json", {})
    if estado.get("fecha") == dia.isoformat() and estado.get("estado") in ("publicado", "omitido", "error"):
        return

    if estado.get("fecha") != dia.isoformat():
        elegidas = elegir(pendientes, dia)
        if len(elegidas) < MINIMO:
            print("Resumen del día: no hay bastantes noticias publicadas hoy.")
            guardar_json("resumen.json", {"fecha": dia.isoformat(), "estado": "omitido"})
            return
        destino = PUBLICACIONES / f"{dia:%Y-%m-%d}" / "resumen.png"
        portada(elegidas, dia, destino)
        guardar_json("resumen.json", {
            "fecha": dia.isoformat(), "estado": "preparado", "preparado": ahora().isoformat(),
            "portada": destino.relative_to(RAIZ).as_posix(), "imagenes": [p["imagen"] for p in elegidas],
            "titulares": [p["titular"] for p in elegidas],
        })
        print("Resumen del día preparado; se publica en la próxima vuelta, cuando la portada esté en GitHub.")
        return

    # La portada tiene que estar ya subida a GitHub para que Instagram pueda descargarla.
    if ahora() - datetime.fromisoformat(estado["preparado"]) < timedelta(minutes=2):
        return
    elegidas = [{"titular": t} for t in estado["titulares"]]
    urls = [url_publica(RAIZ / r) for r in [estado["portada"], *estado["imagenes"]]]
    try:
        estado["instagram_id"] = instagram.publicar_carrusel(urls, texto(elegidas, dia, "instagram"))
    except Exception as error:
        estado["intentos"] = estado.get("intentos", 0) + 1
        print(f"No se pudo publicar el resumen en Instagram: {error}")
        if estado["intentos"] >= 3:
            estado["estado"] = "error"
        guardar_json("resumen.json", estado)
        return
    estado["estado"] = "publicado"
    try:
        if facebook.activo():
            estado["facebook_id"] = facebook.publicar_album(urls, texto(elegidas, dia, "facebook"))
    except Exception as error:
        print(f"No se pudo publicar el resumen en Facebook: {error}")
    guardar_json("resumen.json", estado)
    print("Resumen del día publicado.")
