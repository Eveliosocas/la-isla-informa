"""Reel diario sin voz: la noticia más importante del día contada con texto animado palabra a
palabra (el mismo dibujo y estilo que los Reels de leyendas), con música de fondo y sin IA.

Los Reels son lo que Instagram enseña a gente que aún no sigue la cuenta; las historias solo las
ven los seguidores. Sale uno al día a REEL_DIARIO_HORA (13:00 por defecto) y dura menos de 40 s,
que es lo que admite la API de Instagram. Instagram y Facebook reciben el mismo vídeo.

Prueba sin publicar:  python -m src.reel_diario muestra salida.mp4
"""

from __future__ import annotations

import os
import random
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from . import facebook, instagram, telegram
from .ajustes import PLANTILLAS, ahora, ahora_local, guardar_json, leer_json
from .imagenes import _frases
from .leyendas import FPS, dibujar, tiempos
from .textos import islas_de, pie

ACTIVO = os.environ.get("REEL_DIARIO", "si").lower() in ("si", "sí", "true", "1")
HORA = int(os.environ.get("REEL_DIARIO_HORA", "13"))
MAX_SEGUNDOS = float(os.environ.get("MAX_SEGUNDOS_INSTAGRAM", "39"))
PALABRAS_POR_SEGUNDO = 2.6  # ritmo de lectura cómodo en el móvil
MAX_INTENTOS = 2
MUSICAS = PLANTILLAS.parent / "musica"  # noticias-*.mp3: sintonías propias, sin derechos de terceros

# Dibujo de fondo según la isla (los mismos fondos que las leyendas).
FONDOS = {
    "Tenerife": [{"tipo": "teide", "x": 700, "y": 1050}],
    "La Gomera": [{"tipo": "gomera", "x": 540, "y": 1050}],
    "La Palma": [{"tipo": "volcan", "x": 700, "y": 1050}],
}


def elegir(pendientes: dict) -> dict | None:
    """La noticia más importante de las últimas 18 h que ya salió o está en cola; antes las de Canarias."""
    limite = ahora() - timedelta(hours=18)
    candidatas = [p for p in pendientes.values()
                  if p["estado"] in ("publicada", "aprobada") and not p.get("reel_diario")
                  and p.get("alcance", "canarias") in ("canarias", "nacional")
                  and datetime.fromisoformat(p["propuesta"]) >= limite]
    if not candidatas:
        return None
    return max(candidatas, key=lambda p: (bool(islas_de(p.get("isla"))) or p.get("alcance") == "canarias",
                                          p.get("puntuacion", 0)))


def _cifra(texto: str) -> dict | None:
    """Primera cifra con su unidad para el rótulo que salta (20,5 millones, 384.340 habitantes…)."""
    m = re.search(r"(\d[\d.,]*)\s+(millones|euros|personas|habitantes|años|plazas|kilómetros|grados|%)?", texto)
    if not m or len(m.group(1).strip(".,")) < 2:
        return None
    cifra = m.group(1).strip(".,")
    return {"cifra": cifra, "unidad": m.group(2) or "", "en": cifra, "color": "amarillo"}


def guion(p: dict) -> dict:
    islas = islas_de(p.get("isla"))
    base = {"cielo": "dia", "suelo": "mar", "fondo": FONDOS.get(islas[0] if islas else "", [{"tipo": "isla_niebla"}])}
    portada = {**base, "duracion": 3.6,
               "rotulo": [{"texto": p["titular"], "tam": 78, "peso": 800, "color": "#F2B705"},
                          {"texto": p.get("isla") or "Canarias", "tam": 46, "peso": 600}]}
    final = {**base, "duracion": 3.4,
             "rotulo": [{"texto": f"Fuente: {p['fuente_principal']}", "tam": 40, "peso": 500},
                        {"texto": "Síguenos en @laislainforma", "tam": 52, "peso": 800, "color": "#F2B705"},
                        {"texto": "Noticias verificadas de Canarias, cada día", "tam": 38, "peso": 500}]}
    cuerpo, total = [], portada["duracion"] + final["duracion"]
    for bloque in _frases(p):
        habla = len(bloque.split()) / PALABRAS_POR_SEGUNDO
        duracion = round(habla + 1.0, 2)
        if total + duracion > MAX_SEGUNDOS:
            break
        datos = [d for d in [_cifra(bloque)] if d]
        if not cuerpo and islas and any(i.split()[-1].lower() in bloque.lower() for i in islas):
            datos.append({"etiqueta": islas[0], "en": islas[0].split()[-1]})
        cuerpo.append({**base, "duracion": duracion, "texto": bloque, "datos": datos,
                       "palabras": tiempos(bloque, 0.3, habla)})
        total += duracion
    return {"etiqueta": "NOTICIAS DE CANARIAS", "escenas": [portada, *cuerpo, final]}


def montar(carpeta: Path, total: float, destino: Path) -> None:
    """Fotogramas + sintonía de fondo (sin voz) en un MP4 vertical apto para Reels."""
    pistas = sorted(MUSICAS.glob("noticias-*.mp3"))
    audio = (["-stream_loop", "-1", "-i", str(random.choice(pistas))] if pistas
             else ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"])
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(carpeta / "%05d.jpg"), *audio,
        "-filter_complex", f"[1:a]aresample=44100,volume=0.35,afade=t=out:st={max(0, total - 2):.2f}:d=2[a]",
        "-map", "0:v", "-map", "[a]", "-t", f"{total:.2f}",
        "-c:v", "libx264", "-profile:v", "high", "-pix_fmt", "yuv420p", "-r", str(FPS),
        "-crf", "21", "-maxrate", "3500k", "-bufsize", "7000k",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-movflags", "+faststart", str(destino),
    ], check=True)


def crear_video(p: dict, destino: Path) -> None:
    g = guion(p)
    total = sum(e["duracion"] for e in g["escenas"])
    with tempfile.TemporaryDirectory() as tmp:
        cuadros = Path(tmp) / "cuadros"
        cuadros.mkdir()
        dibujar(g, cuadros)
        montar(cuadros, total, destino)


def main(pendientes: dict) -> None:
    if not ACTIVO:
        return
    local = ahora_local()
    if not (HORA <= local.hour < HORA + 3):
        return
    hoy = local.date().isoformat()
    estado = leer_json("reel_diario.json", {})
    if estado.get("fecha") == hoy and (estado.get("estado") == "publicado" or estado.get("intentos", 0) >= MAX_INTENTOS):
        return
    p = elegir(pendientes)
    if not p:
        return
    estado = {"fecha": hoy, "intentos": (estado.get("intentos", 0) if estado.get("fecha") == hoy else 0) + 1,
              "titular": p["titular"]}
    guardar_json("reel_diario.json", estado)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "reel-diario.mp4"
            crear_video(p, video)
            fallos = []
            try:
                estado["instagram_id"] = instagram.publicar_reel(video, pie(p, "instagram"))
            except Exception as error:
                fallos.append(f"Instagram: {error}")
            try:
                if facebook.activo():
                    estado["facebook_id"] = facebook.publicar_video(video, pie(p, "facebook"))
            except Exception as error:
                fallos.append(f"Facebook: {error}")
            if not estado.get("instagram_id") and not estado.get("facebook_id"):
                raise RuntimeError("; ".join(fallos) or "no hay ninguna red activa")
    except Exception as error:
        print(f"No se pudo hacer el Reel del día: {error}")
        guardar_json("reel_diario.json", estado)
        if estado["intentos"] >= MAX_INTENTOS:
            telegram.avisar(f"⚠️ Hoy no ha salido el Reel del día («{p['titular']}»): {error}")
        return
    estado["estado"] = "publicado"
    p["reel_diario"] = True
    guardar_json("reel_diario.json", estado)
    redes = " y ".join(r for r, k in (("Instagram", "instagram_id"), ("Facebook", "facebook_id")) if estado.get(k))
    telegram.avisar(f"🎬 Publicado el Reel del día en {redes}: «{p['titular']}»."
                    + ("" if not fallos else f"\n⚠️ {'; '.join(fallos)}"))
    print(f"Publicado el Reel del día: {p['titular']}")


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "muestra":
        noticias = leer_json("pendientes.json", {})
        elegida = elegir(noticias) or max(noticias.values(), key=lambda x: x.get("puntuacion", 0))
        crear_video(elegida, Path(sys.argv[2] if len(sys.argv) > 2 else "reel-diario.mp4"))
        print(f"Muestra creada: {elegida['titular']}")
