"""Encuesta semanal: el domingo a mediodía, una pregunta neutral sobre un tema de la semana.

Instagram solo permite encuestas por API en publicaciones del muro (no en historias), así que la
encuesta va en el muro y la historia de ese día invita a votar. En Facebook, que no admite encuestas
por API, se pide la respuesta en comentarios. Una sola llamada a la IA por semana.
Nunca temas políticos, partidistas, de sucesos, tragedias, migración ni religión.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta

import anthropic

from . import facebook, instagram, resumen
from .ajustes import MODELO_IA, PUBLICACIONES, RAIZ, ZONA, ahora, ahora_local, guardar_json, leer_json, url_publica
from .textos import SEGUIR

ACTIVO = os.environ.get("ENCUESTA_SEMANAL", "si").lower() in ("si", "sí", "true", "1")
DIA = int(os.environ.get("ENCUESTA_DIA", "6"))  # 0 = lunes … 6 = domingo
HORA = int(os.environ.get("ENCUESTA_HORA", "12"))
ETIQUETAS = "#NoticiasCanarias #Canarias #EncuestaSemanal #LaIslaInforma"

INSTRUCCIONES = """Preparas la encuesta semanal de «La Isla Informa», una cuenta de noticias de Canarias \
estrictamente neutral. Recibes los titulares publicados esta semana. Elige UNO cuyo tema permita una \
pregunta ligera, práctica o de curiosidad para la gente de Canarias (transporte, tiempo, ocio, cultura, \
deporte, turismo, servicios, consumo, tecnología, medio ambiente cotidiano…).

Prohibido: política, partidos, gobiernos o políticos, elecciones, leyes polémicas, migración, sucesos, \
accidentes, muertes, tragedias, salud de personas concretas, religión, y cualquier tema que divida a la \
gente o que pida juzgar a alguien. Si ningún titular sirve, pon apta=false.

La pregunta: en español, en segunda persona, neutral, sin dar opinión, máximo 90 caracteres. \
Opciones: de 2 a 4, cada una de 1 a 25 caracteres, equilibradas, sin emojis. \
contexto: una frase (máximo 160 caracteres) que recuerde la noticia de forma objetiva, sin opinar."""

ESQUEMA = {
    "type": "object",
    "properties": {
        "apta": {"type": "boolean"},
        "titular_elegido": {"type": "string"},
        "pregunta": {"type": "string"},
        "opciones": {"type": "array", "items": {"type": "string"}},
        "contexto": {"type": "string"},
    },
    "required": ["apta", "titular_elegido", "pregunta", "opciones", "contexto"],
    "additionalProperties": False,
}

EDICION = resumen.Edicion(
    nombre="Encuesta semanal", archivo_estado="encuesta.json", imagen="encuesta.png", variable="ENCUESTA_SEMANAL",
    hora=lambda: HORA, elegir=lambda p, d: [], etiqueta="ENCUESTA SEMANAL", titulo="", entrada="", cierre="",
    hashtags=ETIQUETAS, pie_izq="Tu voto es anónimo", pie_der="Vota ↓",
)


def titulares_semana(pendientes: dict) -> list[str]:
    limite = ahora() - timedelta(days=7)
    return [p["titular"] for p in pendientes.values()
            if p["estado"] == "publicada" and not p.get("alerta")
            and datetime.fromisoformat(p["publicada"]) >= limite]


def preparar_pregunta(titulares: list[str], cliente=None) -> dict | None:
    cliente = cliente or anthropic.Anthropic()
    respuesta = cliente.messages.create(
        model=MODELO_IA, max_tokens=1500, system=INSTRUCCIONES,
        messages=[{"role": "user", "content": "Titulares de la semana:\n" + "\n".join(f"- {t}" for t in titulares[:60])}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": ESQUEMA}},
    )
    texto = next((b.text for b in respuesta.content if b.type == "text"), "")
    datos = json.loads(texto)
    opciones = [o.strip()[:25] for o in datos.get("opciones", []) if o.strip()][:4]
    if not datos.get("apta") or len(opciones) < 2 or not datos.get("pregunta"):
        return None
    while len(adjunto(opciones)) > 200 and len(opciones) > 2:  # límite de Instagram
        opciones.pop()
    datos["opciones"] = opciones
    datos["pregunta"] = datos["pregunta"].strip()[:120]
    return datos


def adjunto(opciones: list[str]) -> str:
    return json.dumps({f"option_{l}": o for l, o in zip("abcd", opciones)}, ensure_ascii=False)


def texto(datos: dict, red: str) -> str:
    if red == "instagram":  # el pie es la pregunta de la encuesta: corto
        return f"{datos['pregunta']}\n\n{datos['contexto']}\n\n{ETIQUETAS}"
    opciones = "\n".join(f"{l}) {o}" for l, o in zip("ABCD", datos["opciones"]))
    return (f"📊 Encuesta de la semana\n\n{datos['pregunta']}\n\n{opciones}\n\n"
            f"{datos['contexto']}\n\nResponde en los comentarios con la letra.\n\n{SEGUIR[red]}\n\n{ETIQUETAS}")


def main(pendientes: dict) -> None:
    if not ACTIVO:
        return
    local = ahora_local()
    if local.weekday() != DIA or not (HORA <= local.hour < HORA + 3):
        return
    dia = local.date()
    estado = leer_json("encuesta.json", {})
    if estado.get("fecha") == dia.isoformat() and estado.get("estado") in ("publicado", "omitido", "error"):
        return

    if estado.get("fecha") != dia.isoformat():
        titulares = titulares_semana(pendientes)
        datos = preparar_pregunta(titulares) if len(titulares) >= 5 else None
        if not datos:
            print("Encuesta semanal: ningún tema neutral esta semana; se omite.")
            guardar_json("encuesta.json", {"fecha": dia.isoformat(), "estado": "omitido"})
            return
        destino = PUBLICACIONES / f"{dia:%Y-%m-%d}" / EDICION.imagen
        edicion = resumen.Edicion(**{**EDICION.__dict__, "titulo": datos["pregunta"]})
        resumen.portada([{"titular": o} for o in datos["opciones"]], dia, destino, edicion, fecha="Vota en la publicación")
        guardar_json("encuesta.json", {"fecha": dia.isoformat(), "estado": "preparado", "preparado": ahora().isoformat(),
                                       "imagen": destino.relative_to(RAIZ).as_posix(), **datos})
        print(f"Encuesta semanal preparada: {datos['pregunta']}")
        return

    if ahora() - datetime.fromisoformat(estado["preparado"]) < timedelta(minutes=2):
        return  # la imagen tiene que estar ya en GitHub
    url = url_publica(RAIZ / estado["imagen"])
    extra = {"poll_attachment": adjunto(estado["opciones"])}
    try:
        try:
            estado["instagram_id"] = instagram.publicar_imagen(url, texto(estado, "instagram"), extra)
            estado["con_encuesta"] = True
        except Exception as error:  # sin encuesta disponible: se pide la respuesta en comentarios
            print(f"Instagram no aceptó la encuesta ({error}); se publica pidiendo respuesta en comentarios.")
            estado["instagram_id"] = instagram.publicar_imagen(url, texto(estado, "facebook").replace(
                SEGUIR["facebook"], SEGUIR["instagram"]))
            estado["con_encuesta"] = False
    except Exception as error:
        estado["intentos"] = estado.get("intentos", 0) + 1
        print(f"No se pudo publicar la encuesta: {error}")
        if estado["intentos"] >= 3:
            estado["estado"] = "error"
        guardar_json("encuesta.json", estado)
        return
    estado["estado"] = "publicado"
    try:
        instagram.publicar_historia(url)
    except Exception as error:
        print(f"No se pudo poner la encuesta en historias: {error}")
    try:
        if facebook.activo():
            estado["facebook_id"] = facebook.publicar_imagen(url, texto(estado, "facebook"))
    except Exception as error:
        print(f"No se pudo publicar la encuesta en Facebook: {error}")
    guardar_json("encuesta.json", estado)
    print("Encuesta semanal publicada.")
