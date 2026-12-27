"""Encuesta semanal: el domingo a mediodía, una pregunta neutral sobre un tema de la semana.

Instagram solo permite encuestas por API en publicaciones del muro (no en historias), así que la
encuesta va en el muro y la historia de ese día invita a votar. En Facebook, que no admite encuestas
por API, se pide la respuesta en comentarios. Una llamada a la IA por semana (dos si la primera
pregunta trata de algo que ya pasó).
Nunca temas políticos, partidistas, de sucesos, tragedias, migración ni religión.
"""

from __future__ import annotations

import html
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path

import anthropic

from . import facebook, instagram, resumen
from .ajustes import MODELO_IA, PLANTILLAS, PUBLICACIONES, RAIZ, ZONA, ahora, ahora_local, guardar_json, leer_json, url_publica
from .textos import SEGUIR

ACTIVO = os.environ.get("ENCUESTA_SEMANAL", "si").lower() in ("si", "sí", "true", "1")
DIA = int(os.environ.get("ENCUESTA_DIA", "6"))  # 0 = lunes … 6 = domingo
HORA = int(os.environ.get("ENCUESTA_HORA", "12"))
DIAS_ABIERTA = 3  # lo que dura la encuesta en Instagram: la pregunta debe valer hasta el final
INTENTOS_IA = 2
ETIQUETAS = "#NoticiasCanarias #Canarias #EncuestaSemanal #LaIslaInforma"

INSTRUCCIONES = """Preparas la encuesta semanal de «La Isla Informa», una cuenta de noticias de Canarias \
estrictamente neutral. Recibes la fecha de hoy y las noticias publicadas esta semana, cada una con el día \
en que se publicó. Elige UNO cuyo tema permita una \
pregunta ligera, práctica o de curiosidad para la gente de Canarias (transporte, tiempo, ocio, cultura, \
deporte, turismo, servicios, consumo, tecnología, medio ambiente cotidiano…).

Prohibido: política, partidos, gobiernos o políticos, elecciones, leyes polémicas, migración, sucesos, \
accidentes, muertes, tragedias, salud de personas concretas, religión, y cualquier tema que divida a la \
gente o que pida juzgar a alguien. Si ningún titular sirve, pon apta=false.

Actualidad: las noticias pueden tener varios días y anunciar algo que YA PASÓ. «Este martes», «mañana» o \
«celebrará» se cuentan desde el día de publicación de esa noticia, no desde hoy. La encuesta sale hoy y \
sigue abierta hasta la fecha de cierre indicada: la pregunta y el contexto tienen que tener sentido todos \
esos días. Descarta eventos, fiestas, cortes, avisos o plazos que ya hayan pasado o que pasen antes del \
cierre, y también los que no sepas cuándo son. Ten en cuenta el calendario: nada de Papá Noel o Nochebuena \
después del 25 de diciembre, ni de Reyes después del 6 de enero.
ultimo_dia: si la pregunta depende de un evento, una fiesta o un plazo, su último día en formato \
AAAA-MM-DD; si vale en cualquier momento, cadena vacía.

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
        "ultimo_dia": {"type": "string"},
    },
    "required": ["apta", "titular_elegido", "pregunta", "opciones", "contexto", "ultimo_dia"],
    "additionalProperties": False,
}

EDICION = resumen.Edicion(
    nombre="Encuesta semanal", archivo_estado="encuesta.json", imagen="encuesta.png", variable="ENCUESTA_SEMANAL",
    hora=lambda: HORA, elegir=lambda p, d: [], etiqueta="ENCUESTA SEMANAL", titulo="", entrada="", cierre="",
    hashtags=ETIQUETAS, pie_izq="Tu voto es anónimo", pie_der="Vota ↓",
)


def noticias_semana(pendientes: dict) -> list[dict]:
    limite = ahora() - timedelta(days=7)
    return [p for p in pendientes.values()
            if p["estado"] == "publicada" and not p.get("alerta")
            and datetime.fromisoformat(p["publicada"]) >= limite]


def _dia(fecha: date) -> str:
    return f"{resumen.DIAS[fecha.weekday()]} {fecha.isoformat()}"


def _linea(noticia: dict) -> str:
    publicada = datetime.fromisoformat(noticia["publicada"]).astimezone(ZONA).date()
    return f"- [publicada el {_dia(publicada)}] {noticia['titular']} — {noticia.get('resumen', '')}"


def caducada(datos: dict, hoy: date) -> bool:
    """True si la pregunta depende de algo que acaba antes de que cierre la encuesta."""
    ultimo = datos.get("ultimo_dia", "").strip()
    if not ultimo:
        return False
    try:
        return date.fromisoformat(ultimo) < hoy + timedelta(days=DIAS_ABIERTA)
    except ValueError:  # depende de una fecha, pero no se entiende: mejor no arriesgarse
        return True


def preparar_pregunta(noticias: list[dict], hoy: date, cliente=None) -> dict | None:
    """Pide la pregunta a la IA. Si sale una caducada, la descarta y prueba una vez más sin esa noticia."""
    cliente = cliente or anthropic.Anthropic()
    descartadas: list[str] = []
    for _ in range(INTENTOS_IA):
        datos = _pedir_pregunta(noticias, hoy, descartadas, cliente)
        if not datos or not caducada(datos, hoy):
            return datos
        print(f"Encuesta descartada por caducada ({datos['ultimo_dia']}): {datos['pregunta']}")
        descartadas.append(f"{datos['titular_elegido']} (pregunta: {datos['pregunta']})")
    return None


def _pedir_pregunta(noticias: list[dict], hoy: date, descartadas: list[str], cliente) -> dict | None:
    mensaje = (f"Hoy es {_dia(hoy)}. La encuesta cierra el {_dia(hoy + timedelta(days=DIAS_ABIERTA))}.\n\n"
               "Noticias de la semana:\n" + "\n".join(_linea(n) for n in noticias[:60]))
    if descartadas:
        mensaje += "\n\nNo uses estos temas, ya han caducado:\n" + "\n".join(f"- {d}" for d in descartadas)
    respuesta = cliente.messages.create(
        model=MODELO_IA, max_tokens=1500, system=INSTRUCCIONES,
        messages=[{"role": "user", "content": mensaje}],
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


def crear_historia(datos: dict, destino: Path) -> None:
    """Imagen vertical (1080×1920) para historias: la del muro sale ampliada y cortada."""
    from playwright.sync_api import sync_playwright

    from .imagenes import _captura, logo

    contenido = (PLANTILLAS / "encuesta_historia.html").read_text(encoding="utf-8")
    for clave, valor in {
        "LOGO_PEQUENO": logo(130),
        "TAM": "84" if len(datos["pregunta"]) < 50 else "74" if len(datos["pregunta"]) < 90 else "64",
        "PREGUNTA": html.escape(datos["pregunta"]),
        "OPCIONES": "".join(f"<li>{html.escape(o)}</li>" for o in datos["opciones"]),
    }.items():
        contenido = contenido.replace("{{" + clave + "}}", valor)
    with sync_playwright() as pw:
        navegador = pw.chromium.launch()
        _captura(navegador.new_page(viewport={"width": 1080, "height": 1920}), contenido, destino)
        navegador.close()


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
        noticias = noticias_semana(pendientes)
        datos = preparar_pregunta(noticias, dia) if len(noticias) >= 5 else None
        if not datos:
            print("Encuesta semanal: ningún tema neutral y vigente esta semana; se omite.")
            guardar_json("encuesta.json", {"fecha": dia.isoformat(), "estado": "omitido"})
            return
        destino = PUBLICACIONES / f"{dia:%Y-%m-%d}" / EDICION.imagen
        edicion = resumen.Edicion(**{**EDICION.__dict__, "titulo": datos["pregunta"]})
        resumen.portada([{"titular": o} for o in datos["opciones"]], dia, destino, edicion, fecha="Vota en la publicación")
        historia = destino.with_name("encuesta-historia.png")
        try:
            crear_historia(datos, historia)
        except Exception as error:  # sin historia, la encuesta del muro sigue adelante
            print(f"No se pudo crear la historia de la encuesta: {error}")
        guardar_json("encuesta.json", {"fecha": dia.isoformat(), "estado": "preparado", "preparado": ahora().isoformat(),
                                       "imagen": destino.relative_to(RAIZ).as_posix(),
                                       "historia": historia.relative_to(RAIZ).as_posix() if historia.exists() else None,
                                       **datos})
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
        if estado.get("historia"):  # nunca la imagen del muro: en historias sale cortada
            instagram.publicar_historia(url_publica(RAIZ / estado["historia"]))
    except Exception as error:
        print(f"No se pudo poner la encuesta en historias: {error}")
    try:
        if facebook.activo():
            estado["facebook_id"] = facebook.publicar_imagen(url, texto(estado, "facebook"))
    except Exception as error:
        print(f"No se pudo publicar la encuesta en Facebook: {error}")
    guardar_json("encuesta.json", estado)
    print("Encuesta semanal publicada.")
