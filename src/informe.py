"""Informe semanal para Evelio por Telegram: qué funcionó mejor en Instagram la semana pasada.

El lunes a las 9:00 lee de Instagram las publicaciones de los últimos 7 días con sus «me gusta»,
comentarios y, si el permiso lo deja, alcance, guardados y compartidos. No gasta IA.
"""

from __future__ import annotations

import os
import re
from collections import defaultdict
from datetime import datetime, timedelta

import requests

from . import telegram
from .ajustes import ahora, ahora_local, guardar_json, leer_json, requerido
from .instagram import _comprobar, base
from .textos import ISLAS

ACTIVO = os.environ.get("INFORME_SEMANAL", "si").lower() in ("si", "sí", "true", "1")
DIA = int(os.environ.get("INFORME_DIA", "0"))  # lunes
HORA = int(os.environ.get("INFORME_HORA", "9"))
METRICAS = "reach,saved,shares"
FIJAS = {"noticiascanarias", "noticiasespaña", "noticiasespana", "laislainforma", "canarias", "españa",
         "buenosdías", "resumendeldía", "encuestasemanal", "aemet"}
ETIQUETAS_ISLA = {i.replace(" ", "").lower(): i for i in ISLAS}


def _media_semana(token: str, usuario: str, desde: datetime) -> list[dict]:
    campos = "id,caption,media_type,media_product_type,timestamp,like_count,comments_count,permalink"
    url, params, todas = f"{base()}/{usuario}/media", {"fields": campos, "limit": 50, "access_token": token}, []
    while url and len(todas) < 400:
        datos = _comprobar(requests.get(url, params=params, timeout=60))
        for m in datos.get("data", []):
            if datetime.fromisoformat(m["timestamp"].replace("+0000", "+00:00")) < desde:
                return todas
            todas.append(m)
        url, params = (datos.get("paging") or {}).get("next"), None
    return todas


def _metricas(token: str, media: dict) -> dict:
    try:
        datos = _comprobar(requests.get(f"{base()}/{media['id']}/insights",
                                        params={"metric": METRICAS, "access_token": token}, timeout=30))
        return {d["name"]: (d.get("values") or [{}])[0].get("value", 0) for d in datos.get("data", [])}
    except Exception:
        return {}  # sin permiso de estadísticas o métrica no disponible para ese tipo


def _formato(m: dict) -> str:
    if m.get("media_product_type") == "REELS":
        return "Reels"
    return "Carruseles" if m.get("media_type") == "CAROUSEL_ALBUM" else "Imágenes"


def _titulo(m: dict) -> str:
    lineas = [l.strip() for l in (m.get("caption") or "").splitlines() if l.strip() and not l.startswith("📍")]
    t = lineas[0] if lineas else "(sin texto)"
    return t if len(t) <= 70 else t[:67] + "…"


def _etiquetas(m: dict) -> list[str]:
    return [h.lower() for h in re.findall(r"#(\w+)", m.get("caption") or "")]


def _puntos(m: dict) -> float:
    """Interacción: los compartidos y guardados valen más que un «me gusta»."""
    return (m.get("like_count", 0) + 2 * m.get("comments_count", 0)
            + 3 * m.get("shares", 0) + 2 * m.get("saved", 0))


def _media(valores: list[float]) -> float:
    return sum(valores) / len(valores) if valores else 0.0


def preparar(media: list[dict], seguidores: int | None, seguidores_antes: int | None, desde, hasta) -> str:
    lineas = [f"📊 Informe semanal de La Isla Informa\n{desde:%d/%m} – {hasta:%d/%m}"]
    if seguidores is not None:
        cambio = f" ({seguidores - seguidores_antes:+d} desde el último informe)" if seguidores_antes is not None else ""
        lineas.append(f"👥 Seguidores en Instagram: {seguidores}{cambio}")
    if not media:
        return "\n\n".join(lineas + ["No hay publicaciones en Instagram esta semana."])
    hay_alcance = any("reach" in m for m in media)

    por_formato = defaultdict(list)
    for m in media:
        por_formato[_formato(m)].append(m)
    lineas.append(f"📰 Publicaciones: {len(media)}\n" + "\n".join(
        f"• {f}: {len(ms)} · media {_media([_puntos(x) for x in ms]):.1f} interacciones"
        + (f" · alcance medio {_media([x.get('reach', 0) for x in ms]):.0f}" if hay_alcance else "")
        for f, ms in sorted(por_formato.items(), key=lambda x: -_media([_puntos(m) for m in x[1]]))))

    mejores = sorted(media, key=_puntos, reverse=True)[:5]
    lineas.append("🏆 Las 5 que mejor funcionaron:\n" + "\n".join(
        f"{i}. {_titulo(m)}\n   ❤️ {m.get('like_count', 0)} 💬 {m.get('comments_count', 0)}"
        + (f" 🔁 {m.get('shares', 0)} 🔖 {m.get('saved', 0)} 👁 {m.get('reach', 0)}" if hay_alcance else "")
        + f"\n   {m.get('permalink', '')}"
        for i, m in enumerate(mejores, 1)))

    por_isla, por_tema = defaultdict(list), defaultdict(list)
    for m in media:
        etiquetas = _etiquetas(m)
        for e in etiquetas:
            if e in ETIQUETAS_ISLA:
                por_isla[ETIQUETAS_ISLA[e]].append(_puntos(m))
        temas = [e for e in etiquetas if e not in FIJAS and e not in ETIQUETAS_ISLA]
        if temas:
            por_tema[temas[-1]].append(_puntos(m))
    if por_isla:
        lineas.append("🏝️ Por isla (media de interacciones):\n" + "\n".join(
            f"• {isla}: {_media(v):.1f} ({len(v)} publ.)"
            for isla, v in sorted(por_isla.items(), key=lambda x: -_media(x[1]))))
    temas = [(t, v) for t, v in por_tema.items() if len(v) >= 2]
    if temas:
        temas.sort(key=lambda x: -_media(x[1]))
        texto = "🏷️ Temas que más gustan: " + ", ".join(f"#{t} ({_media(v):.1f})" for t, v in temas[:5])
        if len(temas) >= 8:
            texto += "\n🏷️ Temas que menos: " + ", ".join(f"#{t} ({_media(v):.1f})" for t, v in temas[-3:][::-1])
        lineas.append(texto)
    if not hay_alcance:
        lineas.append("ℹ️ Sin alcance, guardados ni compartidos: el token no tiene el permiso "
                      "instagram_manage_insights. Solo cuento «me gusta» y comentarios.")
    return "\n\n".join(lineas)


def main() -> None:
    if not ACTIVO:
        return
    local = ahora_local()
    if local.weekday() != DIA or not (HORA <= local.hour < HORA + 3):
        return
    estado = leer_json("informe.json", {})
    if estado.get("fecha") == local.date().isoformat():
        return
    intento = estado.get("ultimo_intento")
    if intento and ahora() - datetime.fromisoformat(intento) < timedelta(minutes=30):
        return  # si falló, se reintenta cada media hora
    estado["ultimo_intento"] = ahora().isoformat()
    guardar_json("informe.json", estado)
    token, usuario = requerido("INSTAGRAM_TOKEN"), requerido("INSTAGRAM_USER_ID")
    desde = ahora() - timedelta(days=7)
    media = _media_semana(token, usuario, desde)
    for m in media:
        m.update(_metricas(token, m))
    try:
        seguidores = _comprobar(requests.get(f"{base()}/{usuario}", params={
            "fields": "followers_count", "access_token": token}, timeout=30)).get("followers_count")
    except Exception:
        seguidores = None
    texto = preparar(media, seguidores, estado.get("seguidores"), desde.astimezone(local.tzinfo), local)
    for i in range(0, len(texto), 4000):  # límite de Telegram por mensaje
        telegram.avisar(texto[i:i + 4000])
    # Se guarda también qué funcionó cada semana (últimas 12), para decidir con datos y no a ojo.
    semana = {"fecha": local.date().isoformat(), "seguidores": seguidores, "publicaciones": [
        {"titulo": _titulo(m), "formato": _formato(m), "fecha": m.get("timestamp"), "me_gusta": m.get("like_count", 0),
         "comentarios": m.get("comments_count", 0), "compartidos": m.get("shares"), "guardados": m.get("saved"),
         "alcance": m.get("reach"), "enlace": m.get("permalink")} for m in sorted(media, key=_puntos, reverse=True)]}
    guardar_json("informe.json", {"fecha": local.date().isoformat(), "seguidores": seguidores
                                  if seguidores is not None else estado.get("seguidores"),
                                  "historial": [*estado.get("historial", []), semana][-12:]})
    print("Informe semanal enviado por Telegram.")
