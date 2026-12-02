"""Envía las noticias propuestas por Telegram y recoge «Aprobar» / «Descartar»."""

from __future__ import annotations

from pathlib import Path

import requests

from .ajustes import requerido

API = "https://api.telegram.org/bot{token}/{metodo}"


def _llamar(metodo: str, archivos=None, **datos):
    url = API.format(token=requerido("TELEGRAM_TOKEN"), metodo=metodo)
    respuesta = requests.post(url, data=datos if archivos else None, json=None if archivos else datos,
                              files=archivos, timeout=60)
    cuerpo = respuesta.json()
    if not cuerpo.get("ok"):
        raise RuntimeError(f"Telegram {metodo}: {cuerpo.get('description')}")
    return cuerpo["result"]


def _botones(id_: str) -> dict:
    return {"inline_keyboard": [[
        {"text": "🖼 Publicar imagen", "callback_data": f"ok:{id_}"},
        {"text": "🎬 Publicar Reel", "callback_data": f"reel:{id_}"},
    ], [
        {"text": "❌ Descartar", "callback_data": f"no:{id_}"},
    ]]}


def proponer(id_: str, publicacion: dict, imagen: Path, enlaces: list[str], automatica: bool = False,
             reel: Path | None = None, en_cola: bool = False) -> int:
    """Manda la imagen y el texto con los botones. Devuelve el id del mensaje.

    Si es automática (última hora muy confirmada), se avisa y no se ponen botones.
    """
    import json

    fuentes = "\n".join(f"• {e}" for e in enlaces[:4])
    tipo = "🔴 ÚLTIMA HORA" if publicacion["tipo"] == "ultima_hora" else "📰 Noticia"
    texto = (
        f"{tipo} · {publicacion['isla']}\n\n"
        f"{publicacion['texto_publicacion']}\n\n"
        f"{' '.join('#' + h for h in publicacion['hashtags'])}\n\n"
        f"Comprobación: {publicacion['motivo']}\n"
        f"Artículos consultados:\n{fuentes}"
    )
    if automatica:
        texto = "⚡ Se publica sola en unos minutos (última hora confirmada).\n\n" + texto
    elif en_cola:
        texto = "🕐 En cola: se publicará sola en su turno. Pulsa Descartar si no quieres que salga.\n\n" + texto
    botones = {"inline_keyboard": [[{"text": "❌ Descartar", "callback_data": f"no:{id_}"}]]} if en_cola else _botones(id_)
    if len(texto) > 1024:  # límite de Telegram para el pie de una foto
        texto = texto[:1020] + "…"
    with imagen.open("rb") as f:
        mensaje = _llamar(
            "sendPhoto",
            archivos={"photo": f},
            chat_id=requerido("TELEGRAM_CHAT_ID"),
            caption=texto,
            **({} if automatica else {"reply_markup": json.dumps(botones)}),
        )
    if reel and reel.exists() and not automatica and not en_cola:
        try:  # vista previa del Reel, como respuesta a la propuesta
            with reel.open("rb") as v:
                _llamar("sendVideo", archivos={"video": v}, chat_id=requerido("TELEGRAM_CHAT_ID"),
                        caption="🎬 Así quedaría el Reel", supports_streaming="true",
                        reply_parameters=json.dumps({"message_id": mensaje["message_id"]}))
        except RuntimeError as error:
            print(f"  No se pudo enviar la vista previa del Reel: {error}")
    return mensaje["message_id"]


def avisar(texto: str) -> None:
    _llamar("sendMessage", chat_id=requerido("TELEGRAM_CHAT_ID"), text=texto)


def recoger_respuestas(desde: int) -> tuple[list[tuple[str, str, int]], int]:
    """Lee los botones pulsados. Devuelve ([(accion, id, mensaje)], siguiente_offset).

    Solo cuenta las pulsaciones del chat de Evelio (TELEGRAM_CHAT_ID).
    """
    dueno = str(requerido("TELEGRAM_CHAT_ID"))
    novedades = _llamar("getUpdates", offset=desde, timeout=0, allowed_updates=["callback_query"])
    respuestas = []
    siguiente = desde
    for n in novedades:
        siguiente = max(siguiente, n["update_id"] + 1)
        boton = n.get("callback_query")
        if not boton:
            continue
        chat = str(boton.get("message", {}).get("chat", {}).get("id", ""))
        if chat != dueno or ":" not in boton.get("data", ""):
            continue
        accion, id_ = boton["data"].split(":", 1)
        aviso = "Descartada" if accion == "no" else "Aprobada, se publicará en su turno"
        try:
            _llamar("answerCallbackQuery", callback_query_id=boton["id"], text=aviso)
        except RuntimeError:
            pass  # la pulsación es antigua; no importa
        respuestas.append((accion, id_, boton["message"]["message_id"]))
    return respuestas, siguiente


def marcar(mensaje_id: int, texto: str) -> None:
    """Quita los botones del mensaje y responde con el resultado."""
    chat = requerido("TELEGRAM_CHAT_ID")
    try:
        _llamar("editMessageReplyMarkup", chat_id=chat, message_id=mensaje_id, reply_markup={"inline_keyboard": []})
    except RuntimeError:
        pass
    _llamar("sendMessage", chat_id=chat, text=texto, reply_parameters={"message_id": mensaje_id})


def mostrar_chat_id() -> None:
    """Ayuda para la puesta en marcha: escribe el id del chat de quien escribió al bot."""
    bot = _llamar("getMe")
    print(f"Bot conectado: @{bot.get('username')} ({bot.get('first_name')})")
    # Por si el bot tuviera un webhook puesto, que se quedaría con los mensajes.
    info = _llamar("getWebhookInfo")
    if info.get("url"):
        print(f"El bot tenía un webhook ({info['url']}); se quita para poder leer los mensajes.")
        _llamar("deleteWebhook")
    novedades = _llamar("getUpdates", timeout=0, allowed_updates=["message", "callback_query"])
    vistos = set()
    for n in novedades:
        chat = ((n.get("message") or {}).get("chat")
                or ((n.get("callback_query") or {}).get("message") or {}).get("chat") or {})
        if chat.get("type") == "private" and chat["id"] not in vistos:
            vistos.add(chat["id"])
            print(f"Chat de {chat.get('first_name', '')}: {chat['id']}")
    if not vistos:
        print("No hay mensajes recientes. Comprueba que escribes al bot de arriba,")
        print("mándale «hola» y vuelve a ejecutar esto en menos de 24 horas.")


if __name__ == "__main__":
    mostrar_chat_id()
