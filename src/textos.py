"""Texto final de cada publicación: pie, invitación a seguir y hashtags (Instagram permite 5)."""

from __future__ import annotations

import re

MAX_HASHTAGS = 5
FIJOS = ("NoticiasCanarias", "LaIslaInforma")

SEGUIR = {
    "instagram": "📲 Síguenos en @laislainforma para más noticias verificadas de Canarias.",
    "facebook": "📲 Sigue la página La Isla Informa para más noticias verificadas de Canarias.",
}


def hashtags(lista: list[str]) -> list[str]:
    """Limpia y deja como mucho 5, sin repetir, asegurando la marca al final."""
    limpios: list[str] = []
    for h in lista:
        h = re.sub(r"[^\wáéíóúüñÁÉÍÓÚÜÑ]", "", h.lstrip("#"))
        if h and h.lower() not in {x.lower() for x in limpios}:
            limpios.append(h)
    if not any(h.lower() in ("noticiascanarias", "noticiasespaña", "noticiasespana") for h in limpios):
        limpios.insert(0, FIJOS[0])
    limpios = [h for h in limpios if h.lower() != "laislainforma"][: MAX_HASHTAGS - 1]
    return limpios + ["LaIslaInforma"]


def pie(p: dict, red: str = "instagram") -> str:
    """Texto completo para publicar en «instagram» o «facebook»."""
    etiquetas = " ".join("#" + h for h in hashtags(p.get("hashtags", [])))
    return f"{p['texto_publicacion'].rstrip()}\n\n{SEGUIR[red]}\n\n{etiquetas}"
