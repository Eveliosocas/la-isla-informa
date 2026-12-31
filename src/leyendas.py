"""Reels de leyendas e historias reales de Canarias: dibujos planos animados por código (sin IA)
y narrados con una voz sintética: ElevenLabs si está el secreto ELEVENLABS_API_KEY y, si no,
Google Text-to-Speech (Chirp 3 HD) con GOOGLE_TTS_KEY.

Salen en los días y la hora fijados (por defecto miércoles y sábado a las 18:00), siguiendo el
orden de config/leyendas.yaml; al acabar la lista se vuelve a empezar. Cada escena dura lo que
tarda la voz en contarla. El vídeo no se guarda en el repositorio: se sube directo a Instagram.

Prueba sin publicar:  python -m src.leyendas muestra gara-y-jonay salida.mp4
"""

from __future__ import annotations

import base64
import json
import os
import random
import subprocess
import sys
import tempfile
from pathlib import Path

import requests
import yaml

from . import facebook, instagram, telegram
from .ajustes import CONFIG, PLANTILLAS, ahora, ahora_local, guardar_json, leer_json
from .textos import SEGUIR

ACTIVO = os.environ.get("LEYENDAS", "si").lower() in ("si", "sí", "true", "1")
DIAS = [int(d) for d in os.environ.get("LEYENDAS_DIAS", "2,5").split(",") if d.strip()]  # 0 = lunes
HORA = int(os.environ.get("LEYENDAS_HORA", "18"))
VOZ = os.environ.get("VOZ_LEYENDAS", "es-ES-Chirp3-HD-Charon")
URL_TTS = "https://texttospeech.googleapis.com/v1/text:synthesize"
# ElevenLabs: id de la voz elegida en su biblioteca (Voice Library → «ID») y modelo multilingüe.
VOZ_ELEVENLABS = os.environ.get("VOZ_ELEVENLABS", "").strip()
MODELO_ELEVENLABS = os.environ.get("MODELO_ELEVENLABS", "eleven_multilingual_v2")
URL_ELEVENLABS = "https://api.elevenlabs.io/v1/text-to-speech/{voz}?output_format=mp3_44100_128"
MUSICAS = PLANTILLAS.parent / "musica" / "leyendas"  # <ambiente>-<n>.mp3 (herramientas/componer_musica_leyendas.py)
FPS = 30
MARGEN = (0.4, 0.7)  # silencio antes y después de cada frase (s)
MAX_INTENTOS = 2
# La API de Instagram rechaza los Reels de más de ~40 s (probado en dic. 2026: 40 s entra, 45 s no).
# Instagram recibe una versión corta (campo «corta» de cada leyenda) y Facebook la entera.
MAX_INSTAGRAM = float(os.environ.get("MAX_SEGUNDOS_INSTAGRAM", "39"))


def cargar() -> list[dict]:
    return yaml.safe_load((CONFIG / "leyendas.yaml").read_text(encoding="utf-8"))


def escenas(leyenda: dict) -> list[dict]:
    """Portada + escenas + cierre, con el texto que narra la voz en cada una."""
    tipo = "Leyendas de Canarias" if leyenda.get("tipo", "leyenda") == "leyenda" else "Historias de Canarias"
    portada = {**leyenda.get("portada", {}), "voz": f"{tipo}. Hoy: {leyenda['titulo']}. {leyenda['gancho']}.",
               "rotulo": [{"texto": leyenda["titulo"], "tam": 110, "peso": 800, "color": "#F2B705"},
                          {"texto": leyenda["gancho"], "tam": 50, "peso": 500}]}
    final = {**leyenda.get("final", {}), "voz": f"{leyenda['cierre']} Síguenos en La Isla Informa para más historias de Canarias.",
             "rotulo": [{"texto": leyenda["cierre"], "tam": 50, "peso": 600},
                        {"texto": "Síguenos en @laislainforma", "tam": 46, "peso": 800, "color": "#F2B705"}]}
    cuerpo = [{**e, "texto": e["voz"]} for e in leyenda["escenas"]]
    return [portada, *cuerpo, final]


def escenas_cortas(leyenda: dict) -> list[dict]:
    """Versión de ~35 s para Instagram: portada breve, las frases de «corta» sobre los dibujos de
    esas escenas y un cierre corto. Los rótulos de datos se quedan solo si la frase nombra su palabra."""
    portada = {**leyenda.get("portada", {}), "voz": f"{leyenda['titulo']}. {leyenda['gancho']}.",
               "rotulo": [{"texto": leyenda["titulo"], "tam": 110, "peso": 800, "color": "#F2B705"},
                          {"texto": leyenda["gancho"], "tam": 50, "peso": 500}]}
    final = {**leyenda.get("final", {}), "voz": "Síguenos para más historias de Canarias.",
             "rotulo": [{"texto": leyenda["titulo"], "tam": 80, "peso": 800, "color": "#F2B705"},
                        {"texto": "Síguenos en @laislainforma", "tam": 46, "peso": 800}]}
    cuerpo = []
    for c in leyenda.get("corta", []):
        base = leyenda["escenas"][c["escena"]]
        voz = c["voz"]
        datos = [d for d in base.get("datos", []) if not isinstance(d.get("en"), str)
                 or str(d["en"]).split()[0].lower() in voz.lower()]
        cuerpo.append({**base, "voz": voz, "texto": voz, "datos": datos})
    return [portada, *cuerpo, final]


def acelerar(voz: Path, factor: float) -> float:
    """Habla un poco más rápido (atempo, sin cambiar el tono) y devuelve la nueva duración."""
    rapida = voz.with_name(voz.stem + "-rapida.mp3")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(voz), "-filter:a", f"atempo={factor:.3f}", str(rapida)], check=True)
    rapida.replace(voz)
    return duracion(voz)


def narrar(texto: str, destino: Path) -> float:
    """Convierte el texto en voz (MP3) y devuelve su duración en segundos."""
    if os.environ.get("ELEVENLABS_API_KEY", "").strip():
        return narrar_elevenlabs(texto, destino)
    return narrar_google(texto, destino)


def narrar_elevenlabs(texto: str, destino: Path) -> float:
    if not VOZ_ELEVENLABS:
        raise RuntimeError("Falta la variable VOZ_ELEVENLABS con el id de la voz de ElevenLabs.")
    respuesta = requests.post(URL_ELEVENLABS.format(voz=VOZ_ELEVENLABS), timeout=120,
                              headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"].strip(), "Content-Type": "application/json"},
                              json={"text": texto, "model_id": MODELO_ELEVENLABS, "language_code": "es",
                                    "voice_settings": {"stability": 0.45, "similarity_boost": 0.8, "style": 0.35}})
    if respuesta.status_code != 200:
        raise RuntimeError(f"ElevenLabs respondió {respuesta.status_code}: {respuesta.text[:300]}")
    destino.write_bytes(respuesta.content)
    return duracion(destino)


def narrar_google(texto: str, destino: Path) -> float:
    cabeceras = {"Content-Type": "application/json"}
    clave = os.environ.get("GOOGLE_TTS_KEY", "").strip()
    if clave:
        cabeceras["X-Goog-Api-Key"] = clave
    respuesta = requests.post(URL_TTS, headers=cabeceras, timeout=120, json={
        "input": {"text": texto},
        "voice": {"languageCode": VOZ[:5], "name": VOZ},
        "audioConfig": {"audioEncoding": "MP3", "sampleRateHertz": 44100},
    })
    if respuesta.status_code != 200:
        raise RuntimeError(f"Google Text-to-Speech respondió {respuesta.status_code}: {respuesta.text[:300]}")
    destino.write_bytes(base64.b64decode(respuesta.json()["audioContent"]))
    return duracion(destino)


def tiempos(texto: str, inicio: float, habla: float) -> list[dict]:
    """Reparte la duración de la voz entre las palabras según su longitud y las pausas de puntuación
    (Chirp 3 HD no da marcas de tiempo; la aproximación basta para resaltar la palabra que suena)."""
    palabras = texto.split()
    pesos = [len(p) + 2 + (6 if p[-1] in ".!?" else 3 if p[-1] in ",;:" else 0) for p in palabras]
    escala, t, salida = habla / sum(pesos), inicio, []
    for p, peso in zip(palabras, pesos):
        hablado = (len(p) + 2) * escala
        salida.append({"p": p, "t0": round(t, 3), "t1": round(t + hablado, 3)})
        t += peso * escala
    return salida


def duracion(archivo: Path) -> float:
    salida = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(archivo)],
                            capture_output=True, text=True, check=True).stdout
    return float(salida.strip())


def dibujar(guion: dict, carpeta: Path) -> None:
    """Captura los fotogramas de la animación (JPEG) con el navegador."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        pagina = navegador.new_page(viewport={"width": 1080, "height": 1920})
        pagina.goto((PLANTILLAS / "leyenda.html").as_uri())
        pagina.evaluate("""Promise.all(['500 40px Inter', '600 40px Inter', '800 40px Inter']
                           .map(f => document.fonts.load(f))).then(() => document.fonts.ready)""")
        total = pagina.evaluate("g => cargar(g).total", guion)
        for n in range(int(total * FPS)):
            datos = pagina.evaluate("t => { render(t); return frame(); }", n / FPS)
            (carpeta / f"{n:05d}.jpg").write_bytes(base64.b64decode(datos.split(",", 1)[1]))
        navegador.close()


def elegir_musica(leyenda: dict, evitar: list[str] = ()) -> Path | None:
    """Una pieza del ambiente de la leyenda (campo «musica»), distinta de las últimas usadas."""
    piezas = sorted(MUSICAS.glob(f"{leyenda.get('musica', '')}-*.mp3")) or sorted(MUSICAS.glob("*.mp3"))
    libres = [p for p in piezas if p.name not in evitar] or piezas
    return random.choice(libres) if libres else None


def montar(carpeta: Path, voces: list[Path], inicios: list[float], total: float, destino: Path,
           musica: Path | None = None) -> None:
    """Une fotogramas, voz y música de fondo en un MP4 vertical apto para Reels."""
    entradas, filtros = [], []
    for i, (voz, inicio) in enumerate(zip(voces, inicios)):
        entradas += ["-i", str(voz)]
        ms = int((inicio + MARGEN[0]) * 1000)
        filtros.append(f"[{i + 1}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={ms}|{ms}[v{i}]")
    n = len(voces)
    filtros.append("".join(f"[v{i}]" for i in range(n)) + f"amix=inputs={n}:normalize=0[voz]")
    mezcla = "[voz]"
    if musica:
        entradas += ["-stream_loop", "-1", "-i", str(musica)]
        filtros.append(f"[{n + 1}:a]aresample=44100,volume=0.10,afade=t=out:st={max(0, total - 2.5):.2f}:d=2.5[mus]")
        filtros.append("[voz][mus]amix=inputs=2:normalize=0:duration=longest[mez]")
        mezcla = "[mez]"
    if len(inicios) > 1:  # «whoosh» corto en cada cambio de escena
        m = n + 2 if musica else n + 1
        entradas += ["-f", "lavfi", "-t", "0.7", "-i", "anoisesrc=color=pink:amplitude=0.6:sample_rate=44100"]
        cortes = inicios[1:]
        filtros.append(f"[{m}:a]bandpass=f=900:w=1400,afade=t=in:d=0.35,afade=t=out:st=0.35:d=0.35,volume=0.22,"
                       f"aformat=channel_layouts=stereo,asplit={len(cortes)}" + "".join(f"[w{j}]" for j in range(len(cortes))))
        for j, c in enumerate(cortes):
            ms = int(max(0, c - 0.45) * 1000)
            filtros.append(f"[w{j}]adelay={ms}|{ms}[wd{j}]")
        filtros.append(f"{mezcla}" + "".join(f"[wd{j}]" for j in range(len(cortes))) + f"amix=inputs={len(cortes) + 1}:normalize=0[conw]")
        mezcla = "[conw]"
    filtros.append(f"{mezcla}alimiter=limit=0.89[a]")
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(carpeta / "%05d.jpg"), *entradas,
        "-filter_complex", ";".join(filtros), "-map", "0:v", "-map", "[a]", "-t", f"{total:.2f}",
        "-c:v", "libx264", "-profile:v", "high", "-pix_fmt", "yuv420p", "-r", str(FPS),
        "-crf", "21", "-maxrate", "3500k", "-bufsize", "7000k",  # dibujos planos: calidad constante y < 50 MB en 2 min
        "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-movflags", "+faststart", str(destino),
    ], check=True)


def crear_video(leyenda: dict, destino: Path, evitar: list[str] = (), corta: bool = False,
                musica: Path | None = None) -> str | None:
    """Crea el Reel y devuelve el nombre de la música usada. Con corta=True, la versión para
    Instagram, que nunca pasa de MAX_INSTAGRAM segundos (si hace falta, la voz va algo más rápida)."""
    musica = musica or elegir_musica(leyenda, evitar)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        lista = escenas_cortas(leyenda) if corta else escenas(leyenda)
        hablas = []
        for i, e in enumerate(lista):
            hablas.append(narrar(e["voz"], tmp / f"voz{i}.mp3"))
        margenes = len(lista) * sum(MARGEN)
        if corta and sum(hablas) + margenes > MAX_INSTAGRAM:
            factor = min(1.25, sum(hablas) / max(1.0, MAX_INSTAGRAM - margenes - 0.3))
            hablas = [acelerar(tmp / f"voz{i}.mp3", factor) for i in range(len(lista))]
            if sum(hablas) + margenes > MAX_INSTAGRAM:
                raise RuntimeError(f"La versión corta dura {sum(hablas) + margenes:.0f} s: acorta las frases de «corta».")
        voces, inicios, t = [], [], 0.0
        for i, (e, habla) in enumerate(zip(lista, hablas)):
            voz = tmp / f"voz{i}.mp3"
            e["duracion"] = round(habla + sum(MARGEN), 2)
            if "texto" in e:  # escenas con subtítulo: palabra a palabra al ritmo de la voz
                e["palabras"] = tiempos(e["voz"], MARGEN[0], habla)
            voces.append(voz)
            inicios.append(t)
            t += e["duracion"]
        etiqueta = "LEYENDAS DE CANARIAS" if leyenda.get("tipo", "leyenda") == "leyenda" else "HISTORIAS DE CANARIAS"
        n, de = numero(leyenda)
        if de > 1:  # como una serie: «LEYENDAS DE CANARIAS 3/7»
            etiqueta += f" {n}/{de}"
        (tmp / "cuadros").mkdir()
        dibujar({"etiqueta": etiqueta, "escenas": lista}, tmp / "cuadros")
        montar(tmp / "cuadros", voces, inicios, t, destino, musica)
    return musica.name if musica else None


DIAS_NOMBRE = ["el lunes", "el martes", "el miércoles", "el jueves", "el viernes", "el sábado", "el domingo"]


def numero(leyenda: dict) -> tuple[int, int]:
    """Capítulo de la serie: posición entre las del mismo tipo (leyendas o historias) del banco."""
    try:
        serie = [l["id"] for l in cargar() if l.get("tipo", "leyenda") == leyenda.get("tipo", "leyenda")]
    except Exception:
        return 1, 1
    return (serie.index(leyenda["id"]) + 1 if leyenda["id"] in serie else 1), len(serie)


def proximo_dia() -> str:
    """Nombre del próximo día de leyenda, contando desde mañana."""
    hoy = ahora_local().weekday()
    for salto in range(1, 8):
        if (hoy + salto) % 7 in DIAS:
            return DIAS_NOMBRE[(hoy + salto) % 7]
    return "pronto"


def pie(leyenda: dict, red: str, proxima: dict | None = None) -> str:
    leyenda_ = leyenda.get("tipo", "leyenda") == "leyenda"
    n, de = numero(leyenda)
    serie = f"{'Leyendas' if leyenda_ else 'Historias'} de Canarias ({n}/{de})" if de > 1 else ""
    siguiente_ = (f"🔔 La próxima, {proximo_dia()}: {proxima['titulo']}. Síguenos para no perdértela.\n\n"
                  if proxima and proxima["id"] != leyenda["id"] else "")
    isla = "".join(leyenda.get("isla", "Canarias").split())
    etiquetas = " ".join(dict.fromkeys(["#LeyendasCanarias" if leyenda_ else "#HistoriaDeCanarias", "#Canarias", f"#{isla}",
                                        "#Mitos" if leyenda_ else "#Historia", "#LaIslaInforma"]))
    aviso = "Leyenda popular canaria." if leyenda_ else "Historia de Canarias."
    return (f"{'📜' if leyenda_ else '🏛️'} {serie + ': ' if serie else ''}{leyenda['titulo']}\n\n{leyenda['pie']}\n\n"
            f"{aviso} Dibujos animados de La Isla Informa, narrados con voz sintética.\n\n"
            f"{siguiente_ or SEGUIR[red].replace('noticias verificadas', 'historias') + chr(10) + chr(10)}{etiquetas}")


def siguiente(banco: list[dict], estado: dict) -> dict:
    hechas = [p["id"] for p in estado.get("publicadas", [])]
    vuelta = hechas[len(hechas) - len(hechas) % len(banco):] if banco else []  # las de la vuelta actual
    return next((l for l in banco if l["id"] not in vuelta), banco[0])


def main() -> None:
    if not ACTIVO:
        return
    local = ahora_local()
    if local.weekday() not in DIAS or not (HORA <= local.hour < HORA + 2):
        return
    hoy = local.date().isoformat()
    estado = leer_json("leyendas.json", {"publicadas": []})
    if any(p["fecha"] == hoy for p in estado["publicadas"]) or estado.get("intentos", {}).get(hoy, 0) >= MAX_INTENTOS:
        return
    banco = cargar()
    if not banco:
        return
    leyenda = siguiente(banco, estado)
    proxima = siguiente(banco, {"publicadas": [*estado["publicadas"], {"id": leyenda["id"]}]})
    estado.setdefault("intentos", {})
    estado["intentos"] = {hoy: estado["intentos"].get(hoy, 0) + 1}
    guardar_json("leyendas.json", estado)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / f"{leyenda['id']}.mp4"
            musica = crear_video(leyenda, video, [p.get("musica") for p in estado["publicadas"][-4:]])
            ig_id = fb_id = None
            fallos = []
            try:  # Instagram: versión corta, con la misma música
                corto = Path(tmp) / f"{leyenda['id']}-instagram.mp4"
                crear_video(leyenda, corto, corta=True, musica=MUSICAS / musica if musica else None)
                ig_id = instagram.publicar_reel(corto, pie(leyenda, "instagram", proxima))
            except Exception as error:
                fallos.append(f"Instagram: {error}")
            try:  # Facebook va aparte: si Instagram falla, la leyenda sale al menos ahí
                if facebook.activo():
                    fb_id = facebook.publicar_video(video, pie(leyenda, "facebook", proxima))
            except Exception as error:
                fallos.append(f"Facebook: {error}")
            if fallos:
                print("No se pudo publicar la leyenda en " + "; ".join(fallos))
            if not ig_id and not fb_id:
                raise RuntimeError("; ".join(fallos) or "no hay ninguna red activa")
    except Exception as error:
        print(f"No se pudo hacer el Reel de la leyenda «{leyenda['titulo']}»: {error}")
        if estado["intentos"][hoy] >= MAX_INTENTOS:
            telegram.avisar(f"⚠️ Hoy no ha salido el Reel de la leyenda «{leyenda['titulo']}»: {error}")
        return
    estado["publicadas"].append({"id": leyenda["id"], "fecha": hoy, "publicada": ahora().isoformat(),
                                 "instagram_id": ig_id, "facebook_id": fb_id, "musica": musica})
    guardar_json("leyendas.json", estado)
    redes = " y ".join(r for r, i in (("Instagram", ig_id), ("Facebook", fb_id)) if i)
    telegram.avisar(f"📜 Publicado el Reel de la leyenda «{leyenda['titulo']}» en {redes}." + ("" if not fallos else f"\n⚠️ {'; '.join(fallos)}"))
    print(f"Publicada la leyenda: {leyenda['titulo']}")


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "muestra":
        banco = {l["id"]: l for l in cargar()}
        usada = crear_video(banco[sys.argv[2]], Path(sys.argv[3] if len(sys.argv) > 3 else f"{sys.argv[2]}.mp4"),
                            corta="--corta" in sys.argv)
        print(f"Muestra creada. Música: {usada}")
    else:
        print(json.dumps([l["id"] for l in cargar()], ensure_ascii=False))
