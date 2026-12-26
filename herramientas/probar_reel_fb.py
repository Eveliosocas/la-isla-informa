"""Diagnóstico: sube un vídeo a Facebook SIN publicarlo, toma su enlace directo y pide a Instagram
que lo descargue como Reel, también SIN publicarlo. Al final borra el vídeo de prueba de Facebook.
Uso: python herramientas/probar_reel_fb.py video.mp4
"""

import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import facebook, instagram  # noqa: E402
from src.ajustes import requerido  # noqa: E402


def avisar(texto: str) -> None:
    print(f"::warning::{texto}", flush=True)


def main(video: Path) -> None:
    inicio = time.monotonic()
    fb = facebook.publicar_video(video, "prueba", publicado=False)
    avisar(f"Facebook (sin publicar): {fb} en {time.monotonic() - inicio:.0f} s")
    try:
        url = facebook.url_video(fb)
        avisar(f"Enlace directo listo a los {time.monotonic() - inicio:.0f} s: {url.split('?')[0][:80]}")
        token, usuario, base = requerido("INSTAGRAM_TOKEN"), requerido("INSTAGRAM_USER_ID"), instagram.base()
        creado = requests.post(f"{base}/{usuario}/media", timeout=60, data={
            "media_type": "REELS", "video_url": url, "caption": "prueba", "access_token": token}).json()
        avisar(f"Contenedor de Instagram: {str(creado)[:200]}")
        ultimo = None
        for i in range(40):  # cada 15 s, pocas consultas para no gastar el límite de la API
            estado = requests.get(f"{base}/{creado['id']}", timeout=30,
                                  params={"fields": "status_code,status", "access_token": token}).json()
            if estado != ultimo:
                avisar(f"Instagram a los {i * 15} s: {str(estado)[:200]}")
                ultimo = estado
            if estado.get("status_code") in ("FINISHED", "ERROR", "EXPIRED"):
                break
            time.sleep(15)
    finally:
        _, token_pagina = facebook.pagina()
        borrado = requests.delete(f"{facebook.BASE}/{fb}", params={"access_token": token_pagina}, timeout=30).json()
        avisar(f"Vídeo de prueba borrado de Facebook: {borrado}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
