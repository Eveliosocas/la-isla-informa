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
from pathlib import Path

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


def _esperar(contenedor: str, token: str, intentos: int = 40, pausa: float = 6) -> None:
    """Instagram procesa la imagen o el vídeo; esperamos a que esté listo."""
    estado: dict = {}
    for _ in range(intentos):
        estado = _comprobar(requests.get(
            f"{base()}/{contenedor}",
            params={"fields": "status_code,status", "access_token": token},
            timeout=30,
        ))
        if estado.get("status_code") == "FINISHED":
            return
        if estado.get("status_code") == "ERROR":
            raise RuntimeError(f"Instagram no pudo procesar el archivo: {estado.get('status')}")
        time.sleep(pausa)
    raise RuntimeError(f"Instagram tardó demasiado en procesar el archivo (último estado: {estado.get('status_code')}).")


def _publicar(contenedor: str, token: str, usuario: str, espera: tuple[int, float] = (40, 6)) -> str:
    _esperar(contenedor, token, *espera)
    return _comprobar(requests.post(
        f"{base()}/{usuario}/media_publish",
        data={"creation_id": contenedor, "access_token": token},
        timeout=60,
    ))["id"]


def publicar_imagen(url_imagen: str, texto: str, extra: dict | None = None) -> str:
    """Publica una imagen en el perfil y devuelve el id de la publicación.

    `extra` añade parámetros de la API, como la encuesta (`poll_attachment`)."""
    token, usuario = requerido("INSTAGRAM_TOKEN"), requerido("INSTAGRAM_USER_ID")
    contenedor = _comprobar(requests.post(
        f"{base()}/{usuario}/media",
        data={"image_url": url_imagen, "caption": texto, "access_token": token, **(extra or {})},
        timeout=60,
    ))["id"]
    return _publicar(contenedor, token, usuario)


def publicar_carrusel(urls: list[str], texto: str) -> str:
    """Publica un carrusel de imágenes (de 2 a 10) y devuelve el id de la publicación."""
    token, usuario = requerido("INSTAGRAM_TOKEN"), requerido("INSTAGRAM_USER_ID")
    hijos = []
    for url in urls[:10]:
        hijo = _comprobar(requests.post(
            f"{base()}/{usuario}/media",
            data={"image_url": url, "is_carousel_item": "true", "access_token": token},
            timeout=60,
        ))["id"]
        _esperar(hijo, token)
        hijos.append(hijo)
    contenedor = _comprobar(requests.post(
        f"{base()}/{usuario}/media",
        data={"media_type": "CAROUSEL", "children": ",".join(hijos), "caption": texto, "access_token": token},
        timeout=60,
    ))["id"]
    return _publicar(contenedor, token, usuario)


def publicar_historia(url_imagen: str) -> str:
    """Publica una imagen vertical como historia."""
    token, usuario = requerido("INSTAGRAM_TOKEN"), requerido("INSTAGRAM_USER_ID")
    contenedor = _comprobar(requests.post(
        f"{base()}/{usuario}/media",
        data={"image_url": url_imagen, "media_type": "STORIES", "access_token": token},
        timeout=60,
    ))["id"]
    return _publicar(contenedor, token, usuario)


def subir_resumable(destino: str, token: str, datos: bytes, trozo: int = 4 * 1024 * 1024) -> None:
    """Sube el vídeo por trozos (cabecera «offset»): Instagram corta cada petición a los ~30 s, y de
    una vez solo entraban los vídeos pequeños (los Reels de noticias), no las leyendas de 2 minutos."""
    offset = 0
    while offset < len(datos):
        respuesta = requests.post(destino, data=datos[offset:offset + trozo], timeout=120, headers={
            "Authorization": f"OAuth {token}", "offset": str(offset), "file_size": str(len(datos))})
        cuerpo = respuesta.json() if respuesta.content else {}
        final = offset + trozo >= len(datos)
        # Un trozo intermedio bien recibido responde 206 «PartialRequestError» (reintentable): se sigue.
        intermedio_ok = not final and respuesta.status_code == 206 and cuerpo.get("debug_info", {}).get("retriable")
        if not intermedio_ok and (respuesta.status_code != 200 or "error" in cuerpo or "debug_info" in cuerpo):
            raise RuntimeError(f"Instagram rechazó la subida del vídeo (byte {offset}): HTTP {respuesta.status_code} {str(cuerpo)[:300]}")
        offset = min(len(datos), offset + trozo)


def publicar_reel(video: Path, texto: str) -> str:
    """Sube el vídeo directamente a Instagram (subida «resumable») y lo publica como Reel."""
    token, usuario = requerido("INSTAGRAM_TOKEN"), requerido("INSTAGRAM_USER_ID")
    creado = _comprobar(requests.post(
        f"{base()}/{usuario}/media",
        data={"media_type": "REELS", "upload_type": "resumable", "caption": texto,
              "share_to_feed": "true", "access_token": token},
        timeout=60,
    ))
    contenedor = creado["id"]
    destino = creado.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{base().rsplit('/', 1)[1]}/{contenedor}"
    subir_resumable(destino, token, video.read_bytes())
    # Un Reel largo (las leyendas duran ~2 min) puede tardar más de 4 minutos en procesarse: hasta 15 min.
    return _publicar(contenedor, token, usuario, espera=(90, 10))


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
