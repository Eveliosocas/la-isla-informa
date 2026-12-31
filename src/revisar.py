"""Recoge las respuestas de Telegram y publica en Instagram lo aprobado, respetando el ritmo.

Se ejecuta cada 20 minutos durante el día (flujo «revisar»).
"""

from __future__ import annotations

import os
import random
from datetime import datetime, timedelta

from . import encuesta, facebook, informe, instagram, leyendas, reel_diario, resumen, telegram
from .ajustes import (
    HORA_FIN, HORA_INICIO, REELS_NOTICIAS, TODO_AUTOMATICO, HORAS_ENTRE_PUBLICACIONES, MAX_PUBLICACIONES_DIA, RAIZ, ZONA,
    ahora, ahora_local, guardar_json, leer_json, url_publica,
)
from .textos import islas_de, pie

# Horas en que más gente mira el móvil: ahí salen las noticias más importantes (cada pico dura 1 h).
HORAS_PICO = [int(h) for h in os.environ.get("HORAS_PICO", "8,13,19").split(",") if h.strip()]
RESERVA_HORAS = 2  # se guardan las mejores para el pico si llega en menos de 2 h
RESERVADAS = 2

# Reparto del volumen: solo las más importantes van al muro (sin contar carruseles ni última hora);
# el resto sale solo en historias, para no cansar a los seguidores.
MAX_MURO_DIA = int(os.environ.get("MAX_MURO_DIA", "3"))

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
            p["formato"] = "reel" if accion == "reel" and p.get("reel") and REELS_NOTICIAS else "imagen"
            como = "como Reel" if p["formato"] == "reel" else "como imagen"
            telegram.marcar(mensaje, f"✅ Aprobada {como}. Se publicará en su turno.")
        else:
            p["estado"] = "descartada"
            telegram.marcar(mensaje, "❌ Descartada.")
    guardar_json("telegram.json", estado_tg)


def caducar(pendientes: dict) -> None:
    for p in pendientes.values():
        horas = CADUCIDAD_APROBADA_HORAS if p["estado"] == "aprobada" else CADUCIDAD_HORAS
        fin_alerta = p.get("fin_alerta")  # un aviso de AEMET ya terminado no se publica
        if p["estado"] in ("esperando", "aprobada") and (
                datetime.fromisoformat(p["propuesta"]) < ahora() - timedelta(hours=horas)
                or (fin_alerta and datetime.fromisoformat(fin_alerta) <= ahora())):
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
    if resumen.matinal_pendiente():
        return False  # la primera publicación del día es el carrusel de la mañana
    if len(hoy) >= MAX_PUBLICACIONES_DIA:
        return False
    proxima = leer_json("ritmo.json", {}).get("proxima")
    if proxima:  # hueco aleatorio fijado al publicar la anterior
        return ahora() >= datetime.fromisoformat(proxima)
    return not hoy or ahora() - max(hoy) >= timedelta(hours=HORAS_ENTRE_PUBLICACIONES)


def fijar_proxima() -> None:
    """Hueco aleatorio hasta la siguiente: entre la mitad y vez y media de la media (30 min → 15-45)."""
    media = HORAS_ENTRE_PUBLICACIONES * 60
    minutos = random.uniform(media * 0.5, media * 1.5)
    guardar_json("ritmo.json", {"proxima": (ahora() + timedelta(minutes=minutos)).isoformat()})


def elegir_formato(pendientes: dict, p: dict) -> str:
    """Más vídeos que imágenes: Reel, salvo que las dos últimas publicaciones ya fueran Reels."""
    if not REELS_NOTICIAS or not p.get("reel"):
        return "imagen"
    ultimas = sorted((x for x in pendientes.values() if x["estado"] == "publicada"), key=lambda x: x["publicada"])[-2:]
    if len(ultimas) == 2 and all(x.get("formato") == "reel" for x in ultimas):
        return "imagen"
    return "reel"


def islas_hoy(pendientes: dict) -> set[str]:
    hoy = ahora_local().date()
    return {i for p in pendientes.values()
            if p["estado"] == "publicada" and datetime.fromisoformat(p["publicada"]).astimezone(ZONA).date() == hoy
            for i in islas_de(p.get("isla"))}


def repartir_islas(resto: list[dict], ya_salieron: set[str]) -> list[dict]:
    """Para que cada isla tenga su noticia: la más antigua de una isla que aún no ha salido hoy pasa delante."""
    for p in resto:
        islas = islas_de(p.get("isla"))
        if islas and not set(islas) & ya_salieron:
            return [p] + [x for x in resto if x is not p]
    return resto


def ordenar(aprobadas: list[dict], ya_salieron: set[str] | None = None) -> list[dict]:
    """Última hora primero. En hora pico, la más importante; fuera de ella, por orden de llegada,
    guardando las 2 mejores si el siguiente pico está cerca (nunca se retiene la última hora)."""
    urgentes = sorted((p for p in aprobadas if p["tipo"] == "ultima_hora"), key=lambda p: p["aprobada"])
    resto = [p for p in aprobadas if p["tipo"] != "ultima_hora"]
    local = ahora_local()
    if local.hour in HORAS_PICO:
        return urgentes + sorted(resto, key=lambda p: (-p.get("puntuacion", 0), p["aprobada"]))
    resto.sort(key=lambda p: p["aprobada"])
    resto = repartir_islas(resto, ya_salieron or set())
    minutos = [(h - local.hour) * 60 - local.minute for h in HORAS_PICO if h > local.hour]
    if minutos and min(minutos) <= RESERVA_HORAS * 60 and len(resto) > RESERVADAS:
        mejores = sorted(resto, key=lambda p: -p.get("puntuacion", 0))[:RESERVADAS]
        resto = [p for p in resto if p not in mejores] + mejores
    return urgentes + resto


def muro_hoy(pendientes: dict) -> int:
    hoy = ahora_local().date()
    return sum(1 for p in pendientes.values()
               if p["estado"] == "publicada" and p.get("formato") in ("imagen", "reel") and p["tipo"] != "ultima_hora"
               and datetime.fromisoformat(p["publicada"]).astimezone(ZONA).date() == hoy)


def va_al_muro(pendientes: dict, p: dict, cola: list[dict]) -> bool:
    """La última hora y los avisos graves, siempre al muro. El resto, solo si es de las más importantes
    de la cola (o es hora pico) y queda cupo, repartido a lo largo del día para no gastarlo pronto."""
    if p["tipo"] == "ultima_hora" or not p.get("historia"):
        return True
    hechas = muro_hoy(pendientes)
    if hechas >= MAX_MURO_DIA:
        return False
    local = ahora_local()
    transcurrido = max(0.0, (local.hour + local.minute / 60 - HORA_INICIO) / max(1, HORA_FIN - HORA_INICIO))
    if hechas > MAX_MURO_DIA * transcurrido:
        return False  # va por delante del ritmo (con 3: huecos desde las 8, 12 y 16 h): esta a historias
    if local.hour in HORAS_PICO:
        return True
    puntos = sorted((x.get("puntuacion", 0) for x in cola), reverse=True)
    mediana = puntos[len(puntos) // 2] if puntos else 0
    return p.get("puntuacion", 0) >= mediana


def publicar_solo_historia(p: dict) -> None:
    """Noticia menos importante: sale solo en historias de Instagram (y de Facebook si se puede)."""
    url = url_publica(RAIZ / p["historia"])
    try:
        p["instagram_id"] = instagram.publicar_historia(url)
    except Exception as error:
        print(f"No se pudo publicar la historia de «{p['titular']}»: {error}")
        p["intentos"] = p.get("intentos", 0) + 1
        if p["intentos"] >= 3:
            p["estado"] = "error"
            telegram.marcar(p["telegram_mensaje"], f"⚠️ No se pudo publicar en historias: {error}")
        return
    p.update(estado="publicada", publicada=ahora().isoformat(), formato="historia")
    fijar_proxima()
    aviso = "📲 Publicada solo en historias de Instagram (el muro queda para las más importantes)."
    try:
        if facebook.activo():
            p["facebook_id"] = facebook.publicar_historia(url)
            aviso += " También en historias de Facebook."
    except Exception as error:
        print(f"No se pudo publicar la historia en Facebook: {error}")
    telegram.marcar(p["telegram_mensaje"], aviso)
    print(f"Publicada en historias: {p['titular']}")


def publicar(pendientes: dict) -> None:
    aprobadas = ordenar([p for p in pendientes.values() if p["estado"] == "aprobada"], islas_hoy(pendientes))
    for p in aprobadas:
        if not toca_publicar(pendientes, p["tipo"] == "ultima_hora"):
            break
        if p.get("formato") in ("auto", "imagen", "reel") and not va_al_muro(pendientes, p, aprobadas):
            publicar_solo_historia(p)
            if p["estado"] != "publicada":
                break  # falló: se reintenta en la próxima vuelta
            continue
        if p.get("formato") == "auto" or (p.get("formato") == "reel" and not REELS_NOTICIAS):
            p["formato"] = elegir_formato(pendientes, p)
        texto = pie(p, "instagram")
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
                    p["facebook_id"] = facebook.publicar_video(RAIZ / p["reel"], pie(p, "facebook"))
                else:
                    p["facebook_id"] = facebook.publicar_imagen(url_publica(RAIZ / p["imagen"]), pie(p, "facebook"))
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
    try:  # carruseles de la mañana y de la noche (antes, para que el de la mañana sea el primero)
        resumen.main(pendientes)
    except Exception as error:  # nunca deben frenar las publicaciones normales
        print(f"No se pudieron hacer los carruseles: {error}")
    publicar(pendientes)
    try:
        reel_diario.main(pendientes)
    except Exception as error:  # el Reel del día nunca debe frenar las publicaciones normales
        print(f"No se pudo hacer el Reel del día: {error}")
    try:
        encuesta.main(pendientes)
    except Exception as error:  # la encuesta nunca debe frenar las publicaciones normales
        print(f"No se pudo hacer la encuesta semanal: {error}")
    try:
        leyendas.main()
    except Exception as error:  # el Reel de leyendas nunca debe frenar las publicaciones normales
        print(f"No se pudo hacer el Reel de leyendas: {error}")
    try:
        informe.main()
    except Exception as error:
        print(f"No se pudo hacer el informe semanal: {error}")
    # Se guarda solo lo de los últimos 7 días para que el archivo no crezca sin fin.
    limite = ahora() - timedelta(days=7)
    pendientes = {k: v for k, v in pendientes.items() if datetime.fromisoformat(v["propuesta"]) >= limite}
    guardar_json("pendientes.json", pendientes)
    print(f"Revisión del {ahora_local():%d/%m %H:%M} terminada.")


if __name__ == "__main__":
    main()
