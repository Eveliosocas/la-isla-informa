"""Publica en Instagram con la API de Instagram.

Funciona con los dos tipos de token que da Meta:
- Inicio de sesión unificado (apps nuevas): token de usuario del sistema (SUAT), empieza
  por «EAA», no caduca y se usa en graph.facebook.com.
- Inicio de sesión con Instagram (apps antiguas): empieza por «IG», dura 60 días y se usa
  en graph.instagram.com.

No necesita página de Facebook. Hace falta:
- INSTAGRAM_TOKEN: el token de acceso.
- INSTAGRAM_USER_ID: el id numérico de la cuenta de Instagram (el flujo «Puesta en marcha -
  ver id de Instagram» lo muestra).
"""

from __future__ import annotations

import os
import time

import requests

from .ajustes import requerido



def es_token_instagram() -> bool:
    return requerido("INSTAGRAM_TOKEN").startswith("IG")


def base() -> str:
    if es_token_instagram():
        return f"https://graph.instagram.com/{os.environ.get('INSTAGRAM_API_VERSION', 'v23.0')}"
    return f"https://graph.facebook.com/{os.environ.get('FACEBOOK_API_VERSION', 'v27.0')}"


def _comprobar(respuesta: requests.Response) -> dict:
    datos = respuesta.json()
    if "error" in datos:
        raise RuntimeError(f"Instagram: {datos['error'].get('message')}")
    return datos


def publicar_imagen(url_imagen: str, texto: str) -> str:
    """Publica una imagen y devuelve el id de la publicación."""
    token = requerido("INSTAGRAM_TOKEN")
    usuario = requerido("INSTAGRAM_USER_ID")
    BASE = base()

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


def mostrar_cuentas() -> None:
    """Ayuda para la puesta en marcha: escribe el id de las cuentas de Instagram del token."""
    token = requerido("INSTAGRAM_TOKEN")
    if es_token_instagram():
        rutas = ["me?fields=user_id,username"]
    else:
        rutas = ["me/assigned_instagram_accounts?fields=id,username", "me/accounts?fields=instagram_business_account{id,username}"]
    for ruta in rutas:
        respuesta = requests.get(f"{base()}/{ruta}", params={"access_token": token}, timeout=30).json()
        print(f"{ruta}:\n{respuesta}\n")
        for cuenta in respuesta.get("data", []):
            if "username" in cuenta and "id" in cuenta:
                # Consulta de solo lectura que exige el permiso de publicar: no publica nada.
                limite = requests.get(
                    f"{base()}/{cuenta['id']}/content_publishing_limit",
                    params={"fields": "quota_usage,config", "access_token": token}, timeout=30,
                ).json()
                ok = "error" not in limite
                print(f"Permiso para publicar en @{cuenta['username']}: {'SÍ' if ok else 'NO'} -> {limite}\n")


def renovar_token() -> str:
    """Pide un token nuevo de 60 días a partir del actual (debe tener más de 24 h)."""
    datos = _comprobar(requests.get(
        "https://graph.instagram.com/refresh_access_token",
        params={"grant_type": "ig_refresh_token", "access_token": requerido("INSTAGRAM_TOKEN")},
        timeout=30,
    ))
    return datos["access_token"]


if __name__ == "__main__":
    mostrar_cuentas()
