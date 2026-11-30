"""Publica en Instagram con la API de Instagram (inicio de sesión de Instagram).

No necesita página de Facebook. Hace falta:
- INSTAGRAM_TOKEN: token de acceso de larga duración (dura 60 días; se renueva solo con
  el flujo «renovar-token», ver README).
- INSTAGRAM_USER_ID: el id numérico de la cuenta profesional de Instagram.
"""

from __future__ import annotations

import os
import time

import requests

from .ajustes import requerido

VERSION = os.environ.get("INSTAGRAM_API_VERSION", "v23.0")
BASE = f"https://graph.instagram.com/{VERSION}"


def _comprobar(respuesta: requests.Response) -> dict:
    datos = respuesta.json()
    if "error" in datos:
        raise RuntimeError(f"Instagram: {datos['error'].get('message')}")
    return datos


def publicar_imagen(url_imagen: str, texto: str) -> str:
    """Publica una imagen y devuelve el id de la publicación."""
    token = requerido("INSTAGRAM_TOKEN")
    usuario = requerido("INSTAGRAM_USER_ID")

    contenedor = _comprobar(requests.post(
        f"{BASE}/{usuario}/media",
        data={"image_url": url_imagen, "caption": texto, "access_token": token},
        timeout=60,
    ))["id"]

    # Instagram procesa la imagen; esperamos a que esté lista (normalmente segundos).
    for _ in range(12):
        estado = _comprobar(requests.get(
            f"{BASE}/{contenedor}",
            params={"fields": "status_code", "access_token": token},
            timeout=30,
        )).get("status_code")
        if estado == "FINISHED":
            break
        if estado == "ERROR":
            raise RuntimeError("Instagram no pudo procesar la imagen.")
        time.sleep(5)

    return _comprobar(requests.post(
        f"{BASE}/{usuario}/media_publish",
        data={"creation_id": contenedor, "access_token": token},
        timeout=60,
    ))["id"]


def renovar_token() -> str:
    """Pide un token nuevo de 60 días a partir del actual (debe tener más de 24 h)."""
    datos = _comprobar(requests.get(
        "https://graph.instagram.com/refresh_access_token",
        params={"grant_type": "ig_refresh_token", "access_token": requerido("INSTAGRAM_TOKEN")},
        timeout=30,
    ))
    return datos["access_token"]
