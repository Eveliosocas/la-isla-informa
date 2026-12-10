"""Publica también en la página de Facebook, con el mismo token que Instagram.

INSTAGRAM_TOKEN puede ser un token de página (no caduca y sirve también para Instagram si la
cuenta está vinculada a la página) o un token de usuario/usuario del sistema con los permisos
pages_show_list, pages_read_engagement y pages_manage_posts. Si no da acceso a ninguna página,
se omite sin afectar a Instagram.
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

import requests

from .ajustes import requerido

BASE = f"https://graph.facebook.com/{os.environ.get('FACEBOOK_API_VERSION', 'v27.0')}"


def _comprobar(respuesta: requests.Response) -> dict:
    datos = respuesta.json()
    if "error" in datos:
        raise RuntimeError(f"Facebook: {datos['error'].get('message')}")
    return datos


@lru_cache(maxsize=1)
def pagina() -> tuple[str, str] | None:
    """(id de la página, token de la página), o None si el token no da acceso a ninguna."""
    token = requerido("INSTAGRAM_TOKEN")
    if token.startswith("IG"):
        return None
    datos = requests.get(f"{BASE}/me/accounts", params={"fields": "id,name,access_token", "access_token": token},
                         timeout=30).json()
    if "error" in datos:
        # Puede ser directamente un token de página: entonces "me" es la propia página.
        yo = requests.get(f"{BASE}/me", params={"fields": "id,name,category", "access_token": token},
                          timeout=30).json()
        if "category" in yo:
            return yo["id"], token
    paginas = datos.get("data") or []
    elegida = os.environ.get("FACEBOOK_PAGE_ID")
    for p in paginas:
        if not elegida or p["id"] == elegida:
            return p["id"], p["access_token"]
    if "error" in datos:
        print(f"Facebook no disponible: {datos['error'].get('message')}")
    return None


def activo() -> bool:
    return pagina() is not None


def publicar_imagen(url_imagen: str, texto: str) -> str:
    id_, token = pagina()
    return _comprobar(requests.post(f"{BASE}/{id_}/photos",
                                    data={"url": url_imagen, "message": texto, "access_token": token},
                                    timeout=120))["id"]


def publicar_album(urls: list[str], texto: str) -> str:
    """Publica varias fotos juntas en una sola publicación de la página."""
    id_, token = pagina()
    fotos = [_comprobar(requests.post(f"{BASE}/{id_}/photos",
                                      data={"url": u, "published": "false", "access_token": token},
                                      timeout=120))["id"] for u in urls]
    datos = {"message": texto, "access_token": token}
    for i, foto in enumerate(fotos):
        datos[f"attached_media[{i}]"] = json.dumps({"media_fbid": foto})
    return _comprobar(requests.post(f"{BASE}/{id_}/feed", data=datos, timeout=120))["id"]


def publicar_historia(url_imagen: str) -> str:
    """Historia de la página: se sube la foto sin publicar y se usa como historia."""
    id_, token = pagina()
    foto = _comprobar(requests.post(f"{BASE}/{id_}/photos",
                                    data={"url": url_imagen, "published": "false", "access_token": token},
                                    timeout=120))["id"]
    return _comprobar(requests.post(f"{BASE}/{id_}/photo_stories",
                                    data={"photo_id": foto, "access_token": token}, timeout=120)).get("post_id", foto)


def publicar_video(video: Path, texto: str) -> str:
    id_, token = pagina()
    with video.open("rb") as v:
        return _comprobar(requests.post(f"{BASE}/{id_}/videos",
                                        data={"description": texto, "access_token": token},
                                        files={"source": (video.name, v, "video/mp4")},
                                        timeout=300))["id"]


if __name__ == "__main__":
    p = pagina()
    print(f"Página de Facebook conectada: {p[0]}" if p else "El token no da acceso a ninguna página de Facebook.")
