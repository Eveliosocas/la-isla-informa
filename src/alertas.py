"""Avisos de AEMET para Canarias: se publican solos, sin gastar IA.

Lee el RSS oficial de avisos de AEMET (formato CAP) cada 30 minutos. Agrupa las zonas con el mismo
fenómeno, nivel y horario en una sola publicación por aviso, con el nivel en el color de la etiqueta:
- amarillo: entra en la cola como noticia importante (sale en su turno);
- naranja o rojo: se publica como última hora, sin esperar turno (dentro del horario de publicación).
Cada aviso se publica una sola vez; si AEMET lo amplía a más zonas o sube de nivel, sale de nuevo.
"""

from __future__ import annotations

import hashlib
import os
import re
from datetime import datetime, timedelta

import feedparser
import requests

from . import telegram
from .ajustes import PUBLICACIONES, RAIZ, ZONA, ahora, ahora_local, guardar_json, leer_json
from .textos import ISLAS, islas_de

ACTIVO = os.environ.get("ALERTAS_AEMET", "si").lower() in ("si", "sí", "true", "1")
URL = "https://www.aemet.es/documentos_d/eltiempo/prediccion/avisos/rss/CAP_AFAC65_RSS.xml"
ENLACE = "https://www.aemet.es/es/eltiempo/prediccion/avisos?l=65"
CADA_MINUTOS = 30
# Solo avisos que empiezan antes de este plazo (los de pasado mañana saldrán cuando se acerquen).
HORAS_ANTELACION = 36
NIVELES = {
    "amarillo": {"color": "#F2B705", "letra": "#0B3A5B", "puntuacion": 30.0},
    "naranja": {"color": "#F28C05", "letra": "#0B3A5B", "puntuacion": 40.0},
    "rojo": {"color": "#D62828", "letra": "#FFFFFF", "puntuacion": 50.0},
}
FENOMENOS = {  # cómo se dice en el titular
    "polvo en suspensión": "calima", "costeros": "fenómenos costeros", "vientos": "viento",
    "lluvias": "lluvia", "tormentas": "tormentas", "temperaturas máximas": "calor",
    "temperaturas mínimas": "frío", "nevadas": "nieve", "nieblas": "niebla", "galernas": "galerna",
    "aludes": "aludes", "rissagas": "rissagas", "temperaturas mínimas extremas": "frío extremo",
}
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre"]
TITULO = re.compile(r"Aviso\.\s*Nivel\s+(\w+)\.\s*(.+?)\.\s*(.+)$", re.I)
HORARIO = re.compile(r"de (\d{2}:\d{2}) (\d{2}-\d{2}-\d{4}).*? a (\d{2}:\d{2}) (\d{2}-\d{2}-\d{4})")


def toca() -> bool:
    if not ACTIVO:
        return False
    ultima = leer_json("alertas.json", {}).get("ultima_comprobacion")
    return not ultima or ahora() - datetime.fromisoformat(ultima) >= timedelta(minutes=CADA_MINUTOS)


def _fecha(texto: str, hora: str) -> datetime:
    # AEMET da la hora oficial de Canarias (WET/WEST), que es la nuestra.
    return datetime.strptime(f"{texto} {hora}", "%d-%m-%Y %H:%M").replace(tzinfo=ZONA)


def leer_avisos() -> list[dict]:
    respuesta = requests.get(URL, timeout=30, headers={"User-Agent": "Mozilla/5.0 (LaIslaInforma)"})
    respuesta.raise_for_status()
    avisos = []
    for e in feedparser.parse(respuesta.content).entries:
        titulo = TITULO.match(e.get("title", "").strip())
        horario = HORARIO.search(e.get("description", "") or e.get("summary", ""))
        if not titulo or not horario:
            continue
        nivel = titulo.group(1).lower()
        if nivel not in NIVELES:
            continue
        avisos.append({
            "nivel": nivel, "fenomeno": titulo.group(2).strip(), "zona": titulo.group(3).strip(),
            "inicio": _fecha(horario.group(2), horario.group(1)), "fin": _fecha(horario.group(4), horario.group(3)),
        })
    return avisos


def agrupar(avisos: list[dict]) -> list[dict]:
    """Un aviso por (fenómeno, nivel, horario) con todas sus zonas."""
    grupos: dict[tuple, dict] = {}
    for a in avisos:
        clave = (a["fenomeno"].lower(), a["nivel"], a["inicio"], a["fin"])
        g = grupos.setdefault(clave, {**a, "zonas": []})
        if a["zona"] not in g["zonas"]:
            g["zonas"].append(a["zona"])
    return list(grupos.values())


def _lista(cosas: list[str]) -> str:
    return cosas[0] if len(cosas) == 1 else ", ".join(cosas[:-1]) + " y " + cosas[-1]


def _dia(momento: datetime) -> str:
    # Fecha explícita: el aviso puede salir horas después de crearse, y «mañana» quedaría mal.
    return f"el {DIAS[momento.weekday()]} {momento.day}"


def _horario(g: dict) -> str:
    inicio, fin = g["inicio"], g["fin"]
    fin_txt = "medianoche" if fin.strftime("%H:%M") == "23:59" else f"las {fin:%H:%M}"
    if inicio.date() == fin.date():
        if inicio.strftime("%H:%M") == "00:00" and fin.strftime("%H:%M") == "23:59":
            return f"{_dia(inicio)} durante todo el día"
        return f"{_dia(inicio)} de {inicio:%H:%M} a {fin_txt}"
    return f"desde {_dia(inicio)} a las {inicio:%H:%M} hasta {_dia(fin)} a {fin_txt}"


def publicacion(g: dict) -> dict:
    nivel, fenomeno = g["nivel"], g["fenomeno"].lower()
    islas = [i for i in ISLAS if any(i in islas_de(z) for z in g["zonas"])]
    if not islas or len(islas) >= 5:
        donde, isla = "Canarias", "Canarias"
    else:
        donde = isla = _lista(islas)
    que = FENOMENOS.get(fenomeno, fenomeno)
    titular = f"Aviso {nivel} por {que} en {donde}"
    horario = _horario(g)
    detalle = f"{que} ({fenomeno})" if que not in (fenomeno, "fenómenos costeros") else que
    resumen = f"AEMET activa el aviso {nivel} por {detalle} {horario}."
    zonas = _lista(g["zonas"])
    consejo = ("Extrema la precaución y sigue las indicaciones de 112 Canarias." if nivel != "amarillo"
               else "Consulta el aviso completo en aemet.es antes de desplazarte.")
    texto = (f"⚠️ {resumen} Zonas afectadas: {zonas}. {consejo}\n\nFuente: AEMET ({ENLACE})")
    tema = {"calima": "Calima", "fenómenos costeros": "Costeros", "viento": "Viento", "lluvia": "Lluvia",
            "calor": "Calor"}.get(que, "Meteorología")
    return {
        "publicable": True, "motivo": "Aviso oficial de AEMET (fuente oficial, sin IA).",
        "tipo": "ultima_hora" if nivel in ("naranja", "rojo") else "noticia",
        "plantilla": "ultima_hora", "etiqueta": f"AVISO {nivel.upper()}",
        "color_etiqueta": NIVELES[nivel]["color"], "color_texto_etiqueta": NIVELES[nivel]["letra"],
        "titular": titular, "resumen": resumen if len(resumen) <= 200 else resumen[:197] + "…",
        "isla": isla, "fuente_principal": "AEMET", "texto_publicacion": texto,
        "hashtags": ["NoticiasCanarias", *[i.replace(" ", "") for i in islas[:1]], "AEMET", tema, "LaIslaInforma"],
        "alerta": True,
    }


def main() -> None:
    """Busca avisos nuevos y los deja en la cola. Devuelve sin hacer nada si no toca."""
    from .imagenes import crear_imagenes, crear_verticales

    estado = leer_json("alertas.json", {"vistos": {}})
    estado["ultima_comprobacion"] = ahora().isoformat()
    try:
        avisos = leer_avisos()
    except Exception as error:
        print(f"No se pudieron leer los avisos de AEMET: {error}")
        guardar_json("alertas.json", estado)
        return
    limite = ahora() + timedelta(hours=HORAS_ANTELACION)
    nuevos = []
    for g in agrupar(avisos):
        if g["fin"] <= ahora() or g["inicio"] > limite:
            continue
        clave = f"{g['fenomeno'].lower()}|{g['inicio']:%Y%m%d%H%M}|{g['fin']:%Y%m%d%H%M}"
        anterior = estado["vistos"].get(clave)
        rango = list(NIVELES).index(g["nivel"])
        if anterior and anterior["rango"] >= rango and set(g["zonas"]) <= set(anterior["zonas"]):
            continue  # ya publicado (igual o más grave, y con las mismas zonas)
        nuevos.append((clave, rango, g))

    pendientes: dict = leer_json("pendientes.json", {})
    hechas = []
    for clave, rango, g in nuevos:
        p = publicacion(g)
        id_ = "aemet" + hashlib.sha1(f"{clave}|{g['nivel']}|{sorted(g['zonas'])}".encode()).hexdigest()[:8]
        imagen = PUBLICACIONES / f"{ahora_local():%Y-%m-%d}" / f"{id_}.png"
        hechas.append((id_, p, imagen, clave, rango, g))
    if hechas:
        crear_imagenes([(p, img) for _, p, img, *_ in hechas])
        try:
            crear_verticales([(p, img.with_name(f"{id_}-historia.png"), img.with_name(f"{id_}-reel.mp4"))
                              for id_, p, img, *_ in hechas])
        except Exception as error:
            print(f"No se pudieron crear historias y Reels de los avisos: {error}")
    for id_, p, imagen, clave, rango, g in hechas:
        historia, reel = imagen.with_name(f"{id_}-historia.png"), imagen.with_name(f"{id_}-reel.mp4")
        urgente = p["tipo"] == "ultima_hora"
        mensaje = telegram.proponer(id_, p, imagen, [ENLACE], automatica=urgente, en_cola=True)
        pendientes[id_] = {
            **p,
            "imagen": imagen.relative_to(RAIZ).as_posix(),
            "historia": historia.relative_to(RAIZ).as_posix() if historia.exists() else None,
            "reel": reel.relative_to(RAIZ).as_posix() if reel.exists() else None,
            "formato": "auto", "enlaces": [ENLACE], "estado": "aprobada", "automatica": urgente,
            "telegram_mensaje": mensaje, "propuesta": ahora().isoformat(), "aprobada": ahora().isoformat(),
            "puntuacion": NIVELES[g["nivel"]]["puntuacion"], "fin_alerta": g["fin"].isoformat(),
        }
        estado["vistos"][clave] = {"rango": rango, "zonas": g["zonas"], "fin": g["fin"].isoformat()}
        print(f"Aviso de AEMET en cola: {p['titular']}")
    # Olvidar los avisos ya terminados.
    estado["vistos"] = {k: v for k, v in estado["vistos"].items()
                        if datetime.fromisoformat(v["fin"]) > ahora() - timedelta(days=1)}
    guardar_json("pendientes.json", pendientes)
    guardar_json("alertas.json", estado)


if __name__ == "__main__":
    main()
