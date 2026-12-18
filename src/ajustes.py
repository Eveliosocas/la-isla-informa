"""Ajustes generales y acceso al estado guardado en el repositorio."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

RAIZ = Path(__file__).resolve().parent.parent
CONFIG = RAIZ / "config"
ESTADO = RAIZ / "estado"
PUBLICACIONES = RAIZ / "publicaciones"
PLANTILLAS = RAIZ / "plantillas"

ZONA = ZoneInfo("Atlantic/Canary")

# Cuántas noticias se proponen cada vez que se busca, y cuántas se publican al día.
CANDIDATAS_POR_BUSQUEDA = int(os.environ.get("CANDIDATAS_POR_BUSQUEDA", "5"))
MAX_PUBLICACIONES_DIA = int(os.environ.get("MAX_PUBLICACIONES_DIA", "24"))
# Horas mínimas entre dos publicaciones, y franja horaria en la que se publica.
HORAS_ENTRE_PUBLICACIONES = float(os.environ.get("HORAS_ENTRE_PUBLICACIONES", "0.5"))
HORA_INICIO = int(os.environ.get("HORA_INICIO", "8"))
HORA_FIN = int(os.environ.get("HORA_FIN", "20"))
# Solo se consideran noticias de las últimas N horas.
HORAS_ANTIGUEDAD = int(os.environ.get("HORAS_ANTIGUEDAD", "24"))

# Las noticias de «última hora» se publican sin esperar aprobación si las confirma una
# fuente oficial o al menos este número de medios de grupos distintos.
# Todo lo verificado entra solo en la cola de publicación; Telegram queda como aviso (con «Descartar»).
TODO_AUTOMATICO = os.environ.get("PUBLICAR_TODO_AUTOMATICO", "si").lower() in ("si", "sí", "true", "1")
ULTIMA_HORA_AUTOMATICA = os.environ.get("ULTIMA_HORA_AUTOMATICA", "si").lower() in ("si", "sí", "true", "1")
# Reels de noticias: desde el 18/12/2026 no se hacen (Evelio quiere los Reels solo para leyendas canarias).
REELS_NOTICIAS = os.environ.get("REELS_NOTICIAS", "no").lower() in ("si", "sí", "true", "1")
MEDIOS_PARA_AUTOMATICA = int(os.environ.get("MEDIOS_PARA_AUTOMATICA", "3"))

MODELO_IA = os.environ.get("MODELO_IA", "claude-opus-5-5")

# Dirección pública donde GitHub sirve los archivos del repositorio.
# GITHUB_REPOSITORY la pone GitHub Actions (por ejemplo "Eveliosocas/la-isla-informa").
REPO = os.environ.get("GITHUB_REPOSITORY", "")
RAMA = os.environ.get("GITHUB_REF_NAME", "main")


def url_publica(ruta: Path) -> str:
    relativa = ruta.resolve().relative_to(RAIZ).as_posix()
    return f"https://raw.githubusercontent.com/{REPO}/{RAMA}/{relativa}"


def ahora() -> datetime:
    return datetime.now(timezone.utc)


def ahora_local() -> datetime:
    return ahora().astimezone(ZONA)


def leer_json(nombre: str, defecto):
    ruta = ESTADO / nombre
    if not ruta.exists():
        return defecto
    return json.loads(ruta.read_text(encoding="utf-8"))


def guardar_json(nombre: str, datos) -> None:
    ESTADO.mkdir(parents=True, exist_ok=True)
    ruta = ESTADO / nombre
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def requerido(nombre: str) -> str:
    valor = os.environ.get(nombre, "").strip()
    if not valor:
        raise SystemExit(f"Falta el secreto {nombre}. Añádelo en Settings › Secrets and variables › Actions.")
    return valor
