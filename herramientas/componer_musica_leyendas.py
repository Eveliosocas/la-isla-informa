"""Compone las músicas de fondo de los Reels de leyendas: piezas originales por ambiente.

Igual que las sintonías de noticias, se sintetizan aquí mismo (sin derechos de terceros ni atribución).
Cada ambiente tiene varias piezas para que dos Reels seguidos no suenen igual.
Uso: python herramientas/componer_musica_leyendas.py  → crea musica/leyendas/<ambiente>-<n>.mp3
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from componer_musica import SR, bombo, nota, pad, poner  # noqa: E402

DESTINO = Path(__file__).resolve().parent.parent / "musica" / "leyendas"
DURACION = 150  # s; en el vídeo se repite si la historia es más larga


def piano(f: float, dur: float) -> np.ndarray:
    t = np.arange(int(dur * SR)) / SR
    onda = sum(np.sin(2 * np.pi * f * k * t) * np.exp(-t * (1.2 + k * 0.9)) / k for k in (1, 2, 3, 4))
    return onda * np.minimum(1, t / 0.003)


def timple(f: float, dur: float) -> np.ndarray:
    """Cuerda pulsada brillante (aire de timple), con armónicos que se apagan rápido."""
    t = np.arange(int(dur * SR)) / SR
    onda = sum(np.sin(2 * np.pi * f * k * t) * np.exp(-t * (3 + k * 2.5)) / k ** 0.8 for k in range(1, 7))
    return onda * np.minimum(1, t / 0.002)


def flauta(f: float, dur: float) -> np.ndarray:
    t = np.arange(int(dur * SR)) / SR
    vib = 1 + 0.004 * np.sin(2 * np.pi * 5 * t) * np.minimum(1, t / 0.4)
    fase = 2 * np.pi * f * np.cumsum(vib) / SR
    onda = np.sin(fase) + 0.15 * np.sin(2 * fase) + 0.05 * np.sin(3 * fase)
    a = np.minimum(1, t / 0.12) * np.minimum(1, (dur - t) / 0.25).clip(0)
    return onda * a


def tambor(f0: float, dur: float = 0.6) -> np.ndarray:
    t = np.arange(int(dur * SR)) / SR
    f = f0 + f0 * 0.8 * np.exp(-t * 25)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 6)


def dron(f: float, dur: float) -> np.ndarray:
    t = np.arange(int(dur * SR)) / SR
    lfo = 0.7 + 0.3 * np.sin(2 * np.pi * 0.11 * t)
    return (np.sin(2 * np.pi * f * t) + 0.4 * np.sin(2 * np.pi * f * 1.5 * t)) * lfo


def melodia(rng, escala: list[int], n: int) -> list[int]:
    """Paseo suave por la escala: pasos cortos, alguna nota repetida."""
    i, notas = len(escala) // 2, []
    for _ in range(n):
        i = int(np.clip(i + rng.choice([-2, -1, -1, 0, 1, 1, 2]), 0, len(escala) - 1))
        notas.append(escala[i])
    return notas


def pieza(ambiente: str, semilla: int) -> np.ndarray:
    rng = np.random.default_rng(semilla)
    pista = np.zeros(int((DURACION + 20) * SR))  # holgura: el último compás puede pasarse
    tono = int(rng.integers(-3, 4))  # cada pieza en otra tonalidad
    if ambiente == "misterio":  # lento, menor, dron grave y notas sueltas de piano
        bpm, acordes = 64, [[45, 48, 52], [41, 45, 48], [44, 47, 52], [45, 48, 52]]
        escala = [57, 59, 60, 62, 64, 65, 68, 69, 71, 72]
    elif ambiente == "epica":  # tambores, menor con fuerza
        bpm, acordes = 92, [[50, 53, 57], [46, 50, 53], [48, 52, 55], [45, 49, 52]]
        escala = [62, 64, 65, 67, 69, 70, 72, 74, 76, 77]
    elif ambiente == "romantica":  # piano y flauta, mayor tranquilo
        bpm, acordes = 72, [[48, 52, 55], [45, 48, 52], [41, 45, 48], [43, 47, 50]]
        escala = [60, 62, 64, 67, 69, 72, 74, 76, 79]
    else:  # «tradicional»: aire festivo de timple en compás de 3
        bpm, acordes = 112, [[43, 47, 50], [48, 52, 55], [50, 54, 57], [43, 47, 50]]
        escala = [67, 69, 71, 72, 74, 76, 78, 79, 81]
    acordes = [[n + tono for n in a] for a in acordes]
    escala = [n + tono for n in escala]
    pulso = 60 / bpm
    tiempos = 3 if ambiente == "tradicional" else 4
    compas = tiempos * pulso
    t0, k = 0.0, 0
    while t0 < DURACION:
        acorde = acordes[k % len(acordes)]
        dur = 2 * compas
        intro = t0 < 2 * dur  # los primeros compases, solo fondo
        poner(pista, pad([nota(n + 12) for n in acorde], dur + 0.6), t0, 0.20 if ambiente != "tradicional" else 0.10)
        if ambiente == "misterio":
            poner(pista, dron(nota(acorde[0] - 12), dur + 0.6) * np.minimum(1, np.arange(int((dur + 0.6) * SR)) / SR / 0.8), t0, 0.12)
            for c in range(2):
                for p in rng.choice(tiempos * 2, size=3, replace=False):
                    poner(pista, piano(nota(int(rng.choice(escala))), 3.0), t0 + c * compas + p * pulso / 2, 0.09)
        elif ambiente == "epica":
            for c in range(2):
                base = t0 + c * compas
                for b in range(4):
                    if not intro:
                        poner(pista, tambor(70 if b % 2 == 0 else 95), base + b * pulso, 0.45 if b == 0 else 0.3)
                        poner(pista, tambor(140, 0.25), base + b * pulso + pulso / 2, 0.12)
                    poner(pista, piano(nota(acorde[b % 3] + 12), pulso * 1.5), base + b * pulso, 0.10)
                if not intro and c == 1:
                    for j, n in enumerate(melodia(rng, escala, 4)):
                        poner(pista, flauta(nota(n), pulso * 1.1), base + j * pulso, 0.10)
            poner(pista, bombo(0.6), t0, 0.35)
        elif ambiente == "romantica":
            for c in range(2):
                base = t0 + c * compas
                arp = [0, 1, 2, 1, 2, 1, 0, 1]
                for j, a in enumerate(arp):
                    poner(pista, piano(nota(acorde[a] + 12 + (12 if j == 4 else 0)), 2.0), base + j * pulso / 2, 0.11)
                if not intro:
                    notas = melodia(rng, escala, 2)
                    poner(pista, flauta(nota(notas[0]), pulso * 2.2), base, 0.09)
                    poner(pista, flauta(nota(notas[1]), pulso * 1.8), base + 2 * pulso, 0.08)
        else:
            for c in range(2):
                base = t0 + c * compas
                for b in range(3):  # rasgueo: bajo en el 1, acorde en el 2 y 3
                    if b == 0:
                        poner(pista, piano(nota(acorde[0] - 12), pulso), base, 0.18)
                    else:
                        for s, n in enumerate(acorde + [acorde[0] + 12]):
                            poner(pista, timple(nota(n + 12), pulso), base + b * pulso + s * 0.012, 0.07)
                    if not intro:
                        poner(pista, tambor(180, 0.2), base + b * pulso, 0.10 if b else 0.18)
                if not intro:
                    for j, n in enumerate(melodia(rng, escala, 3)):
                        poner(pista, timple(nota(n + 12), pulso * 1.2), base + j * pulso + pulso / 2, 0.10)
        t0 += dur
        k += 1
    pista = pista[: int(DURACION * SR)]
    pista = np.convolve(pista, np.ones(4) / 4, mode="same")
    pista *= 0.16 / np.sqrt(np.mean(pista ** 2))  # mismo volumen medio en todas las piezas
    pista = np.tanh(pista * 1.1) / 1.1  # sin picos que saturen
    for borde, curva in ((slice(0, int(1.5 * SR)), np.linspace(0, 1, int(1.5 * SR))),
                         (slice(-int(3 * SR), None), np.linspace(1, 0, int(3 * SR)))):
        pista[borde] *= curva
    return pista


AMBIENTES = {"misterio": 3, "epica": 3, "romantica": 2, "tradicional": 2}  # piezas por ambiente


def main() -> None:
    DESTINO.mkdir(parents=True, exist_ok=True)
    for ambiente, cuantas in AMBIENTES.items():
        for n in range(1, cuantas + 1):
            audio = pieza(ambiente, semilla=n * 101 + len(ambiente))
            estereo = np.stack([audio, np.roll(audio, int(0.015 * SR))], axis=1)
            with tempfile.TemporaryDirectory() as tmp:
                wav = Path(tmp) / "a.wav"
                with wave.open(str(wav), "wb") as w:
                    w.setnchannels(2)
                    w.setsampwidth(2)
                    w.setframerate(SR)
                    w.writeframes((estereo * 32767).astype("<i2").tobytes())
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-b:a", "128k",
                                str(DESTINO / f"{ambiente}-{n}.mp3")], check=True)
            print(f"{ambiente}-{n}.mp3")


if __name__ == "__main__":
    main()
