"""Busca noticias, las verifica, las redacta, crea su imagen y las propone por Telegram.

Se ejecuta varias veces al día desde GitHub Actions (flujo «buscar»).
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta

from . import telegram
from .agrupar import agrupar, seleccionar
from .ajustes import MEDIOS_PARA_AUTOMATICA, TODO_AUTOMATICO, ULTIMA_HORA_AUTOMATICA
from .ajustes import CANDIDATAS_POR_BUSQUEDA, PUBLICACIONES, RAIZ, ahora, ahora_local, guardar_json, leer_json, requerido
from .fuentes import recoger_todo
from .fotos import buscar_foto
from .imagenes import crear_imagenes, crear_verticales
from .redactar import SinSaldo, redactar


def main() -> None:
    # Comprobar las claves antes de gastar nada en la IA.
    for secreto in ("ANTHROPIC_API_KEY", "TELEGRAM_TOKEN", "TELEGRAM_CHAT_ID"):
        requerido(secreto)
    print(f"Búsqueda del {ahora_local():%d/%m/%Y %H:%M} (hora de Canarias)")
    print("Leyendo fuentes…")
    articulos = recoger_todo()
    noticias = agrupar(articulos)
    vistas: list[str] = leer_json("vistas.json", [])
    candidatas = seleccionar(noticias, set(vistas), CANDIDATAS_POR_BUSQUEDA)
    print(f"{len(articulos)} artículos, {len(noticias)} noticias distintas, {len(candidatas)} confirmadas y nuevas.")

    pendientes: dict = leer_json("pendientes.json", {})
    redactadas = []
    puntuaciones: dict[str, float] = {}
    for noticia in candidatas:
        if len(redactadas) >= CANDIDATAS_POR_BUSQUEDA:
            break
        vistas.append(noticia.clave())  # no volver a proponerla, se publique o no
        print(f"- [{noticia.puntuacion():.1f}] {noticia.articulos[0].titulo} ({len(noticia.grupos)} medios, oficial={noticia.oficial})")
        try:
            publicacion = redactar(noticia)
        except SinSaldo as error:
            print(f"Sin saldo o clave de la IA no válida: {error}")
            avisos = leer_json("avisos.json", {})
            ultimo = avisos.get("sin_saldo")
            if not ultimo or ahora() - datetime.fromisoformat(ultimo) > timedelta(hours=12):
                telegram.avisar(
                    "⚠️ La Isla Informa no puede redactar noticias: la IA (Anthropic) rechaza las peticiones "
                    "por falta de saldo o porque la clave no es válida.\n\n"
                    "Recarga saldo en console.anthropic.com → Billing. Lo ya preparado se sigue publicando, "
                    "pero no entran noticias nuevas hasta que haya saldo."
                )
                avisos["sin_saldo"] = ahora().isoformat()
                guardar_json("avisos.json", avisos)
            vistas.pop()  # no darla por vista: se intentará otra vez cuando haya saldo
            break
        if not publicacion:
            continue
        id_ = hashlib.sha1(noticia.clave().encode()).hexdigest()[:10]
        imagen = PUBLICACIONES / f"{ahora_local():%Y-%m-%d}" / f"{id_}.png"
        enlaces = [a.enlace for a in noticia.articulos if a.enlace]
        automatica = (
            ULTIMA_HORA_AUTOMATICA
            and publicacion["tipo"] == "ultima_hora"
            and (noticia.oficial or len(noticia.grupos) >= MEDIOS_PARA_AUTOMATICA)
            and not noticia.desmentida
        )
        foto = imagen.with_name(f"{id_}-foto.jpg")
        credito = buscar_foto(enlaces, foto) if publicacion["tipo"] == "noticia" else None
        if credito:
            publicacion["foto"] = foto.relative_to(RAIZ).as_posix()
            publicacion["credito_foto"] = credito
            publicacion["texto_publicacion"] += f"\nFoto: {credito}"
        puntuaciones[id_] = noticia.puntuacion()
        redactadas.append((id_, publicacion, imagen, enlaces, automatica))

    crear_imagenes([(p, img) for _, p, img, _, _ in redactadas])
    verticales = {id_: (img.with_name(f"{id_}-historia.png"), img.with_name(f"{id_}-reel.mp4"))
                  for id_, _, img, _, _ in redactadas}
    try:
        crear_verticales([(p, *verticales[id_]) for id_, p, _, _, _ in redactadas])
    except Exception as error:  # sin historia ni Reel, la publicación normal sigue adelante
        print(f"No se pudieron crear historias y Reels: {error}")

    for id_, publicacion, imagen, enlaces, automatica in redactadas:
        historia, reel = verticales[id_]
        en_cola = automatica or TODO_AUTOMATICO
        mensaje = telegram.proponer(id_, publicacion, imagen, enlaces, automatica, reel, en_cola)
        pendientes[id_] = {
            **publicacion,
            "imagen": imagen.relative_to(PUBLICACIONES.parent).as_posix(),
            "historia": historia.relative_to(PUBLICACIONES.parent).as_posix() if historia.exists() else None,
            "reel": reel.relative_to(PUBLICACIONES.parent).as_posix() if reel.exists() else None,
            "formato": "auto" if en_cola else "imagen",
            "enlaces": enlaces,
            # Las automáticas quedan aprobadas: «revisar» las publica justo después.
            "estado": "aprobada" if en_cola else "esperando",
            "automatica": automatica,
            "telegram_mensaje": mensaje,
            "propuesta": ahora().isoformat(),
            "puntuacion": round(puntuaciones[id_], 2),
        }
        if en_cola:
            pendientes[id_]["aprobada"] = ahora().isoformat()
        print(f"  Enviada a Telegram: {publicacion['titular']}")

    if not redactadas:
        print("No hay noticias nuevas que cumplan las reglas en esta búsqueda.")

    guardar_json("pendientes.json", pendientes)
    guardar_json("vistas.json", vistas[-1000:])


if __name__ == "__main__":
    main()
