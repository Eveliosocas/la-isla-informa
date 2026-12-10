"""Texto final de cada publicación: pie, invitación a seguir y hashtags (Instagram permite 5)."""

from __future__ import annotations

import re

MAX_HASHTAGS = 5
FIJOS = ("NoticiasCanarias", "LaIslaInforma")

SEGUIR = {
    "instagram": "📲 Síguenos en @laislainforma para más noticias verificadas de Canarias.",
    "facebook": "📲 Sigue la página La Isla Informa para más noticias verificadas de Canarias.",
}


ISLAS = ["El Hierro", "La Palma", "La Gomera", "Tenerife", "Gran Canaria", "Fuerteventura", "Lanzarote", "La Graciosa"]


def islas_de(isla: str | None) -> list[str]:
    """Las islas que nombra el campo «isla» de la noticia (puede traer varias o «Canarias»)."""
    texto = (isla or "").lower()
    return [i for i in ISLAS if i.lower() in texto]


def _etiqueta_isla(isla: str) -> str:
    return isla.replace(" ", "")


def hashtags(lista: list[str], islas: list[str] | None = None) -> list[str]:
    """Limpia y deja como mucho 5, sin repetir: «NoticiasCanarias», la isla (aunque la IA la olvide),
    el resto por orden y la marca al final. Con isla concreta sobra el genérico «Canarias»."""
    limpios: list[str] = []
    for h in lista:
        h = re.sub(r"[^\wáéíóúüñÁÉÍÓÚÜÑ]", "", h.lstrip("#"))
        if h and h.lower() not in {x.lower() for x in limpios}:
            limpios.append(h)
    generales = [h for h in limpios if h.lower() in ("noticiascanarias", "noticiasespaña", "noticiasespana")][:1] or [FIJOS[0]]
    de_isla = [_etiqueta_isla(i) for i in (islas or [])[:2]]
    quitar = {x.lower() for x in generales + de_isla} | {"laislainforma"}
    if de_isla:
        quitar.add("canarias")
    resto = [h for h in limpios if h.lower() not in quitar]
    return (generales + de_isla + resto)[: MAX_HASHTAGS - 1] + ["LaIslaInforma"]


def pie(p: dict, red: str = "instagram") -> str:
    """Texto completo para publicar en «instagram» o «facebook».

    Si la noticia es de una isla concreta, empieza con «📍 Isla» para que se vea de un vistazo."""
    islas = islas_de(p.get("isla"))
    etiquetas = " ".join("#" + h for h in hashtags(p.get("hashtags", []), islas))
    cabecera = f"📍 {' · '.join(islas)}\n\n" if islas and len(islas) <= 2 else ""
    return f"{cabecera}{p['texto_publicacion'].rstrip()}\n\n{SEGUIR[red]}\n\n{etiquetas}"
