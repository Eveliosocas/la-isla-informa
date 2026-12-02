"""Recoge las respuestas de Telegram y publica en Instagram lo aprobado, respetando el ritmo.

Se ejecuta cada 20 minutos durante el día (flujo «revisar»).
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta

from . import facebook, instagram, telegram
from .ajustes import (
    HORA_FIN, HORA_INICIO, TODO_AUTOMATICO, HORAS_ENTRE_PUBLICACIONES, MAX_PUBLICACIONES_DIA, RAIZ, ZONA,
    ahora, ahora_local, guardar_json, leer_json, url_publica,
)

CADUCIDAD_HORAS = 12  # una propuesta sin respuesta en 12 h ya no es actualidad
CADUCIDAD_APROBADA_HORAS = 24  # una aprobada que no salió por la noche aún puede salir por la mañana


def recoger(pendientes: dict) -> None:
    estado_tg = leer_json("telegram.json", {"offset": 0})
    respuestas, estado_tg["offset"] = telegram.recoger_respuestas(estado_tg["offset"])
    for accion, id_, mensaje in respuestas:
        p = pendientes.get(id_)
        if not p or p["estado"] not in ("esperando", "aprobada"):
            continue
        if p["estado"] == "aprobada" and accion != "no":
            continue  # ya en cola: solo se puede descartar
        if accion in ("ok", "reel"):
            p["estado"] = "aprobada"
            p["aprobada"] = ahora().isoformat()
            p["formato"] = "reel" if accion == "reel" and p.get("reel") else "imagen"
            como = "como Reel" if p["formato"] == "reel" else "como imagen"
            telegram.marcar(mensaje, f"✅ Aprobada {como}. Se publicará en su turno.")
        else:
            p["estado"] = "descartada"
            telegram.marcar(mensaje, "❌ Descartada.")
    guardar_json("telegram.json", estado_tg)


def caducar(pendientes: dict) -> None:
    for p in pendientes.values():
        horas = CADUCIDAD_APROBADA_HORAS if p["estado"] == "aprobada" else CADUCIDAD_HORAS
        if p["estado"] in ("esperando", "aprobada") and datetime.fromisoformat(p["propuesta"]) < ahora() - timedelta(hours=horas):
            p["estado"] = "caducada"
            telegram.marcar(p["telegram_mensaje"], "⌛ Caducada sin publicar: ya no es actualidad.")


def toca_publicar(pendientes: dict, urgente: bool) -> bool:
    hora = ahora_local()
    if not (HORA_INICIO <= hora.hour < HORA_FIN):
        return False
    hoy = [
        datetime.fromisoformat(p["publicada"]) for p in pendientes.values()
        if p["estado"] == "publicada" and datetime.fromisoformat(p["publicada"]).astimezone(ZONA).date() == hora.date()
    ]
    if urgente:
        return True  # la última hora no espera turno
    if len(hoy) >= MAX_PUBLICACIONES_DIA:
        return False
    proxima = leer_json("ritmo.json", {}).get("proxima")
    if proxima:  # hueco aleatorio fijado al publicar la anterior
        return ahora() >= datetime.fromisoformat(proxima)
    return not hoy or ahora() - max(hoy) >= timedelta(hours=HORAS_ENTRE_PUBLICACIONES)


def fijar_proxima() -> None:
    """Hueco aleatorio hasta la siguiente: entre la mitad y vez y media de la media (40 min → 20-60)."""
    media = HORAS_ENTRE_PUBLICACIONES * 60
    minutos = random.uniform(media * 0.5, media * 1.5)
    guardar_json("ritmo.json", {"proxima": (ahora() + timedelta(minutes=minutos)).isoformat()})


def elegir_formato(pendientes: dict, p: dict) -> str:
    """Más vídeos que imágenes: Reel, salvo que las dos últimas publicaciones ya fueran Reels."""
    if not p.get("reel"):
        return "imagen"
    ultimas = sorted((x for x in pendientes.values() if x["estado"] == "publicada"), key=lambda x: x["publicada"])[-2:]
    if len(ultimas) == 2 and all(x.get("formato") == "reel" for x in ultimas):
        return "imagen"
    return "reel"


def publicar(pendientes: dict) -> None:
    aprobadas = sorted(
        (p for p in pendientes.values() if p["estado"] == "aprobada"),
        key=lambda p: (p["tipo"] != "ultima_hora", p["aprobada"]),
    )
    for p in aprobadas:
        if not toca_publicar(pendientes, p["tipo"] == "ultima_hora"):
            break
        if p.get("formato") == "auto":
            p["formato"] = elegir_formato(pendientes, p)
        texto = f"{p['texto_publicacion']}\n\n{' '.join('#' + h for h in p['hashtags'])}"
        try:
            if p.get("formato") == "reel":
                ig_id = instagram.publicar_reel(RAIZ / p["reel"], texto)
            else:
                ig_id = instagram.publicar_imagen(url_publica(RAIZ / p["imagen"]), texto)
        except Exception as error:
            print(f"No se pudo publicar «{p['titular']}»: {error}")
            p["intentos"] = p.get("intentos", 0) + 1
            if p["intentos"] >= 3:
                p["estado"] = "error"
                telegram.marcar(p["telegram_mensaje"], f"⚠️ No se pudo publicar en Instagram: {error}")
            break
        p["estado"] = "publicada"
        p["publicada"] = ahora().isoformat()
        if p["tipo"] != "ultima_hora":
            fijar_proxima()
        p["instagram_id"] = ig_id
        aviso = "⚡ Publicada automáticamente en Instagram." if p.get("automatica") else "📲 Publicada en Instagram."
        if p.get("historia"):
            try:
                instagram.publicar_historia(url_publica(RAIZ / p["historia"]))
                aviso += " También en historias."
            except Exception as error:
                print(f"No se pudo publicar la historia: {error}")
        try:
            if facebook.activo():
                if p.get("formato") == "reel":
                    p["facebook_id"] = facebook.publicar_video(RAIZ / p["reel"], texto)
                else:
                    p["facebook_id"] = facebook.publicar_imagen(url_publica(RAIZ / p["imagen"]), texto)
                aviso += " Y en Facebook."
        except Exception as error:
            print(f"No se pudo publicar en Facebook: {error}")
        telegram.marcar(p["telegram_mensaje"], aviso)
        print(f"Publicada: {p['titular']}")


def main() -> None:
    pendientes: dict = leer_json("pendientes.json", {})
    recoger(pendientes)
    if TODO_AUTOMATICO:  # las que quedaron esperando respuesta de antes del cambio entran en la cola
        for p in pendientes.values():
            if p["estado"] == "esperando" and datetime.fromisoformat(p["propuesta"]) > ahora() - timedelta(hours=6):
                p.update(estado="aprobada", aprobada=ahora().isoformat(), formato="auto")
    caducar(pendientes)
    publicar(pendientes)
    # Se guarda solo lo de los últimos 7 días para que el archivo no crezca sin fin.
    limite = ahora() - timedelta(days=7)
    pendientes = {k: v for k, v in pendientes.items() if datetime.fromisoformat(v["propuesta"]) >= limite}
    guardar_json("pendientes.json", pendientes)
    print(f"Revisión del {ahora_local():%d/%m %H:%M} terminada.")


if __name__ == "__main__":
    main()
