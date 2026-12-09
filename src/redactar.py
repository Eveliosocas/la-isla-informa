"""Redacta cada noticia con Claude, usando solo lo que dicen las fuentes."""

from __future__ import annotations

import json

import anthropic

from .agrupar import Noticia
from .ajustes import MODELO_IA

INSTRUCCIONES = """Eres el redactor de «La Isla Informa», una cuenta de Instagram de noticias verificadas de \
Canarias y de España. Recibes varios artículos de medios distintos sobre un mismo hecho y decides si se puede \
publicar y cómo.

Reglas, sin excepciones:
- Usa SOLO datos que aparezcan en los artículos. No añadas cifras, nombres, lugares ni horas que no estén ahí.
- Si los artículos se contradicen en un dato, omite ese dato.
- Hechos, no opinión: sin adjetivos valorativos, sin postura política, sin titulares exagerados.
- Sucesos: nunca nombres de víctimas ni de menores; presunción de inocencia («presunto», «investigado»).
- Si es un rumor, una opinión, publicidad, deporte sin interés general, horóscopo o algo que no es noticia, \
marca publicable=false.
- Si algún artículo es de un verificador de bulos que lo desmiente, marca publicable=false.
- Español de España, claro y cercano, apto para todos los públicos.

Formato:
- titular: máximo 70 caracteres, sin punto final.
- resumen: 1 o 2 frases, máximo 200 caracteres: qué ha pasado, dónde y cuándo.
- tipo: «ultima_hora» solo si es urgente para la población (emergencia, alerta, corte grave); si no, «noticia».
- fuente_principal: el nombre exacto del medio u organismo que mejor respalda la noticia (de la lista recibida).
- texto_publicacion: el pie de foto de Instagram. Un párrafo de 2 a 4 frases ampliando el resumen, una línea \
en blanco y «Fuente: <medios>». Máximo 900 caracteres. Sin emojis salvo, como mucho, uno al principio.
- hashtags: exactamente 5, sin el símbolo # y sin espacios ni tildes raras, en este orden: \
NoticiasCanarias (o NoticiasEspaña si el hecho es fuera de Canarias), la isla (Tenerife, GranCanaria, \
Lanzarote…) o la comunidad, el municipio si consta en los artículos (si no, Canarias o España), el tema en \
una palabra (Sanidad, Tráfico, Empleo, Educación, Vivienda…) y LaIslaInforma. Usa los nombres tal y como los \
busca la gente.
- motivo: una frase explicando por qué se puede o no se puede publicar."""

ESQUEMA = {
    "type": "object",
    "properties": {
        "publicable": {"type": "boolean"},
        "motivo": {"type": "string"},
        "tipo": {"type": "string", "enum": ["noticia", "ultima_hora"]},
        "titular": {"type": "string"},
        "resumen": {"type": "string"},
        "isla": {"type": "string"},
        "fuente_principal": {"type": "string"},
        "texto_publicacion": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "publicable", "motivo", "tipo", "titular", "resumen", "isla",
        "fuente_principal", "texto_publicacion", "hashtags",
    ],
    "additionalProperties": False,
}


def _describir(noticia: Noticia) -> str:
    lineas = [f"Isla o zona detectada: {noticia.isla}", "", "Artículos:"]
    for i, a in enumerate(noticia.articulos[:8], 1):
        etiqueta = " (FUENTE OFICIAL)" if a.oficial else " (VERIFICADOR DE BULOS)" if a.verificador else ""
        fecha = a.fecha.strftime("%Y-%m-%d %H:%M UTC") if a.fecha else "sin fecha"
        lineas.append(f"{i}. [{a.medio}{etiqueta}] {fecha}\n   Titular: {a.titulo}")
        if a.resumen:
            lineas.append(f"   Entradilla: {a.resumen}")
    return "\n".join(lineas)


class SinSaldo(RuntimeError):
    """La IA rechaza las peticiones por falta de crédito o por una clave no válida."""


def redactar(noticia: Noticia, cliente: anthropic.Anthropic | None = None) -> dict | None:
    """Devuelve la publicación redactada, o None si no se puede publicar."""
    cliente = cliente or anthropic.Anthropic()
    try:
        respuesta = cliente.beta.messages.create(
            model=MODELO_IA,
            max_tokens=4000,
            system=INSTRUCCIONES,
            messages=[{"role": "user", "content": _describir(noticia)}],
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": ESQUEMA}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.RateLimitError:
        print("  Límite de uso de la IA alcanzado; se reintentará en la próxima búsqueda.")
        return None
    except anthropic.APIStatusError as error:
        mensaje = str(error.message).lower()
        if error.status_code in (401, 402, 403) or "credit balance" in mensaje or "billing" in mensaje:
            raise SinSaldo(f"{error.status_code}: {error.message}") from error
        print(f"  Error de la IA ({error.status_code}): {error.message}")
        return None
    except anthropic.APIConnectionError:
        print("  No se pudo conectar con la IA.")
        return None

    if respuesta.stop_reason != "end_turn":
        print(f"  La IA no terminó la redacción ({respuesta.stop_reason}).")
        return None
    texto = next((b.text for b in respuesta.content if b.type == "text"), "")
    datos = json.loads(texto)
    if not datos["publicable"]:
        print(f"  Descartada por la IA: {datos['motivo']}")
        return None
    return datos
