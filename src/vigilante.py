"""Bucle que mantiene el sistema en marcha sin depender de los horarios de GitHub.

GitHub retrasa o se salta muchas ejecuciones programadas, así que un único trabajo corre
unas 5 h y media: mira Telegram cada minuto (los botones responden enseguida), publica cuando
toca, lanza las búsquedas a su hora (6 al día) y, al terminar, el flujo se vuelve a lanzar a sí mismo.
"""

from __future__ import annotations

import os
import subprocess
import time
from datetime import datetime, timedelta

from . import alertas, buscar, revisar
from .ajustes import ZONA, ahora, ahora_local, guardar_json, leer_json

HORAS_BUSQUEDA = [int(h) for h in os.environ.get("HORAS_BUSQUEDA", "7,9,11,13,15,17").split(",")]
MINUTOS = float(os.environ.get("MINUTOS_VIGILANCIA", "330"))
PAUSA = 60


def _git(*args: str) -> None:
    subprocess.run(["git", *args], check=True)


def guardar(mensaje: str) -> None:
    """Sube a GitHub el estado y las imágenes (las imágenes deben estar publicadas antes de usarlas)."""
    _git("add", "estado", "publicaciones")
    if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode == 0:
        return
    _git("commit", "-q", "-m", f"{mensaje} {ahora():%Y-%m-%dT%H:%M}")
    for intento in range(4):
        if subprocess.run(["git", "pull", "-q", "--rebase"]).returncode == 0 and \
                subprocess.run(["git", "push", "-q"]).returncode == 0:
            return
        time.sleep(5 * (intento + 1))
    print("⚠️ No se pudo subir el estado a GitHub; se reintentará en la próxima vuelta.")


def ultimo_turno() -> datetime:
    """La hora de búsqueda más reciente que ya ha pasado (hoy o ayer)."""
    local = ahora_local()
    for dias in (0, 1):
        dia = (local - timedelta(days=dias)).date()
        for h in sorted(HORAS_BUSQUEDA, reverse=True):
            turno = datetime(dia.year, dia.month, dia.day, h, tzinfo=ZONA)
            if turno <= local:
                return turno
    return local


def toca_buscar() -> bool:
    estado = leer_json("busquedas.json", {})
    ultima = estado.get("ultima")
    return not ultima or datetime.fromisoformat(ultima) < ultimo_turno()


def main() -> None:
    fin = time.monotonic() + MINUTOS * 60
    print(f"Vigilancia iniciada {ahora_local():%d/%m %H:%M} durante {MINUTOS:.0f} min.")
    while time.monotonic() < fin:
        try:
            if toca_buscar():
                guardar_json("busquedas.json", {"ultima": ahora().isoformat()})
                buscar.main()
                guardar("Búsqueda")
            if alertas.toca():  # avisos de AEMET (se suben antes de publicarlos)
                alertas.main()
                guardar("Alertas")
            revisar.main()
            guardar("Revisión")
        except (Exception, SystemExit) as error:  # una vuelta fallida no para el sistema
            print(f"⚠️ Error en esta vuelta: {error!r}")
        time.sleep(PAUSA)
    print("Fin del turno de vigilancia; el flujo se relanza solo.")


if __name__ == "__main__":
    main()
