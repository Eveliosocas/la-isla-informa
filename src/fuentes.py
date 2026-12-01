"""Descarga las noticias recientes de todas las fuentes configuradas."""

from __future__ import annotations

import html
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus

import feedparser
import requests
import yaml

from .ajustes import CONFIG, HORAS_ANTIGUEDAD, ahora

AGENTE = "LaIslaInforma/1.0 (lector de noticias RSS)"


@dataclass
class Articulo:
    titulo: str
    resumen: str
    enlace: str
    medio: str
    grupo: str
    oficial: bool = False
    verificador: bool = False
    fecha: datetime | None = None
    extra: dict = field(default_factory=dict)


def cargar_config() -> dict:
    return yaml.safe_load((CONFIG / "fuentes.yaml").read_text(encoding="utf-8"))


def _limpiar(texto: str) -> str:
    texto = re.sub(r"<[^>]+>", " ", texto or "")
    return re.sub(r"\s+", " ", html.unescape(texto)).strip()


def _fecha(entrada) -> datetime | None:
    for clave in ("published_parsed", "updated_parsed"):
        valor = entrada.get(clave)
        if valor:
            return datetime(*valor[:6], tzinfo=timezone.utc)
    return None


def _descargar(url: str, intentos: int = 3):
    for intento in range(intentos):
        respuesta = requests.get(url, headers={"User-Agent": AGENTE}, timeout=20)
        if respuesta.status_code == 429 and intento < intentos - 1:
            time.sleep(10 * (intento + 1))  # demasiadas peticiones seguidas: esperar y reintentar
            continue
        respuesta.raise_for_status()
        return feedparser.parse(respuesta.content)


def leer_feed(fuente: dict) -> list[Articulo]:
    datos = _descargar(fuente["url"])
    articulos = []
    for e in datos.entries:
        articulos.append(
            Articulo(
                titulo=_limpiar(e.get("title", "")),
                resumen=_limpiar(e.get("summary", ""))[:600],
                enlace=e.get("link", ""),
                medio=fuente["nombre"],
                grupo=fuente.get("grupo", fuente["nombre"]),
                oficial=bool(fuente.get("oficial")),
                verificador=bool(fuente.get("verificador")),
                fecha=_fecha(e),
            )
        )
    return articulos


def leer_google_news(consulta: str, config: dict) -> list[Articulo]:
    url = f"https://news.google.com/rss/search?q={quote_plus(consulta)}+when:1d&hl=es&gl=ES&ceid=ES:es"
    datos = _descargar(url)
    grupos = config.get("grupos_por_medio", {})
    oficiales = {o.lower() for o in config.get("medios_oficiales", [])}
    articulos = []
    for e in datos.entries:
        medio = (e.get("source") or {}).get("title", "").strip()
        titulo = _limpiar(e.get("title", ""))
        # Google Noticias añade " - Medio" al final del titular.
        if medio and titulo.endswith(f" - {medio}"):
            titulo = titulo[: -len(medio) - 3].strip()
        if not medio:
            continue
        articulos.append(
            Articulo(
                titulo=titulo,
                resumen="",
                enlace=e.get("link", ""),
                medio=medio,
                grupo=grupos.get(medio, medio.lower()),
                oficial=medio.lower() in oficiales,
                fecha=_fecha(e),
                extra={"via": "google-news", "consulta": consulta},
            )
        )
    return articulos


def recoger_todo(registro=print) -> list[Articulo]:
    """Devuelve los artículos de las últimas horas de todas las fuentes."""
    config = cargar_config()
    limite = ahora() - timedelta(hours=HORAS_ANTIGUEDAD)
    todos: list[Articulo] = []

    tareas = [(f["nombre"], lambda f=f: leer_feed(f)) for f in config.get("feeds", [])]
    tareas += [
        (f"Google Noticias: {q}", lambda q=q: leer_google_news(q, config))
        for q in config.get("busquedas_google_news", [])
    ]
    for nombre, tarea in tareas:
        if nombre.startswith("Google Noticias"):
            time.sleep(3)  # Google limita las peticiones muy seguidas
        try:
            articulos = tarea()
        except Exception as error:  # una fuente caída no detiene el resto
            registro(f"  ✗ {nombre}: {error}")
            continue
        recientes = [a for a in articulos if a.titulo and (a.fecha is None or a.fecha >= limite)]
        registro(f"  ✓ {nombre}: {len(recientes)} artículos recientes")
        todos.extend(recientes)
    return todos
