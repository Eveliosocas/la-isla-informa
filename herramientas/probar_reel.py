"""Diagnóstico: sube un vídeo a Instagram como Reel SIN publicarlo y muestra qué responde Instagram.

Crea el contenedor, sube el archivo y consulta su estado durante 15 minutos; nunca llama a
media_publish, así que no sale nada en la cuenta (el contenedor caduca solo).
Uso: python herramientas/probar_reel.py video.mp4
"""

import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import instagram  # noqa: E402
from src.ajustes import requerido  # noqa: E402


def avisar(texto: str) -> None:
    print(f"::warning::{texto}", flush=True)  # anotación visible en el resumen del flujo


def main(video: Path, intentos: int = 90) -> None:
    token, usuario, base = requerido("INSTAGRAM_TOKEN"), requerido("INSTAGRAM_USER_ID"), instagram.base()
    datos = video.read_bytes()
    avisar(f"{video.name}: {len(datos) / 1e6:.1f} MB")
    creado = requests.post(f"{base}/{usuario}/media", timeout=60, data={
        "media_type": "REELS", "upload_type": "resumable", "caption": "prueba", "share_to_feed": "true", "access_token": token}).json()
    contenedor = creado["id"]
    destino = creado.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{base.rsplit('/', 1)[1]}/{contenedor}"
    inicio = time.monotonic()
    try:
        subida = requests.post(destino, headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(len(datos))},
                               data=datos, timeout=300)
        avisar(f"{video.name} subida ({time.monotonic() - inicio:.0f} s): HTTP {subida.status_code} {subida.text[:300]}")
    except Exception as error:
        avisar(f"Subida falló ({time.monotonic() - inicio:.0f} s): {error!r}")
    ultimo = None
    for i in range(intentos):
        estado = requests.get(f"{base}/{contenedor}", timeout=30,
                              params={"fields": "status_code,status", "access_token": token}).json()
        if estado != ultimo:
            avisar(f"{video.name} estado a los {i * 10} s: {str(estado)[:200]}")
            ultimo = estado
        if estado.get("status_code") in ("FINISHED", "ERROR", "EXPIRED"):
            break
        time.sleep(10)


if __name__ == "__main__":
    for ruta in sys.argv[1:]:
        avisar(f"=== {ruta}")
        main(Path(ruta), intentos=int(__import__("os").environ.get("INTENTOS", "90")))
