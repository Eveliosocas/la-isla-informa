"""Compone las músicas de fondo de los Reels: sintonías originales de estilo informativo.

Se generan aquí mismo con síntesis, así que no tienen derechos de terceros ni piden atribución.
Uso: python herramientas/componer_musica.py  → crea musica/noticias-1.mp3, -2 y -3.
"""

from __future__ import annotations

import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

SR = 44100
DESTINO = Path(__file__).resolve().parent.parent / "musica"


def nota(n: float) -> float:
    """Frecuencia de una nota MIDI."""
    return 440.0 * 2 ** ((n - 69) / 12)


def env(longitud: int, ataque: float, caida: float) -> np.ndarray:
    t = np.arange(longitud) / SR
    return np.minimum(1, t / max(ataque, 1e-4)) * np.exp(-t / caida)


def pluck(f: float, dur: float) -> np.ndarray:
    t = np.arange(int(dur * SR)) / SR
    onda = np.sign(np.sin(2 * np.pi * f * t)) * 0.3 + np.sin(2 * np.pi * f * t) * 0.7
    onda += 0.3 * np.sin(2 * np.pi * 2 * f * t)
    return onda * env(len(t), 0.004, 0.12)


def pad(fs: list[float], dur: float) -> np.ndarray:
    t = np.arange(int(dur * SR)) / SR
    s = sum(np.sin(2 * np.pi * f * t) + 0.5 * np.sin(2 * np.pi * f * 1.003 * t) for f in fs)
    a = np.minimum(1, t / 0.6) * np.minimum(1, (dur - t) / 0.6)
    return s / len(fs) * a


def bajo(f: float, dur: float) -> np.ndarray:
    t = np.arange(int(dur * SR)) / SR
    return (np.sin(2 * np.pi * f * t) + 0.25 * np.sin(2 * np.pi * 2 * f * t)) * env(len(t), 0.005, 0.25)


def bombo(dur: float = 0.35) -> np.ndarray:
    t = np.arange(int(dur * SR)) / SR
    f = 50 + 90 * np.exp(-t * 30)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 9)


def tic(dur: float = 0.05, rng=np.random.default_rng(1)) -> np.ndarray:
    n = int(dur * SR)
    ruido = rng.standard_normal(n)
    ruido = np.diff(ruido, prepend=0)  # agudo, como un segundero
    return ruido * np.exp(-np.arange(n) / SR * 90)


def poner(pista: np.ndarray, sonido: np.ndarray, inicio: float, vol: float) -> None:
    i = int(inicio * SR)
    j = min(len(pista), i + len(sonido))
    pista[i:j] += sonido[: j - i] * vol


def componer(bpm: int, acordes: list[list[int]], arpegio: list[int], compases_por_acorde: int, vueltas: int) -> np.ndarray:
    pulso = 60 / bpm
    compas = 4 * pulso
    total = len(acordes) * compases_por_acorde * compas * vueltas
    pista = np.zeros(int((total + 1) * SR))
    t0 = 0.0
    for v in range(vueltas):
        for acorde in acordes:
            dur = compases_por_acorde * compas
            poner(pista, pad([nota(n + 12) for n in acorde], dur), t0, 0.16)
            for c in range(compases_por_acorde):
                base = t0 + c * compas
                for k in range(16):  # semicorcheas: el «pulso» de informativo
                    n = acorde[arpegio[k % len(arpegio)] % len(acorde)] + 24 + 12 * (arpegio[k % len(arpegio)] // len(acorde))
                    poner(pista, pluck(nota(n), pulso / 4 * 1.8), base + k * pulso / 4, 0.10 if k % 4 else 0.16)
                    poner(pista, tic(), base + k * pulso / 4, 0.05 if k % 2 else 0.09)
                for b in range(4):
                    if v > 0 or acordes.index(acorde) > 0 or c > 0:  # el ritmo entra tras el primer compás
                        poner(pista, bombo(), base + b * pulso, 0.55)
                    poner(pista, bajo(nota(acorde[0] - 12), pulso * 0.9), base + b * pulso + (pulso / 2 if b % 2 else 0), 0.35)
            t0 += dur
    pista = pista[: int(total * SR)]
    # Suavizar: quitar algo de agudos con una media móvil y normalizar.
    pista = np.convolve(pista, np.ones(3) / 3, mode="same")
    pista /= np.max(np.abs(pista)) * 1.12
    cola = int(1.5 * SR)
    pista[-cola:] *= np.linspace(1, 0, cola)
    return pista


PIEZAS = {
    # Re menor, tenso y serio (bpm, acordes como notas MIDI, patrón de arpegio)
    "noticias-1": (118, [[50, 53, 57], [46, 50, 53], [48, 52, 55], [45, 49, 52]], [0, 1, 2, 3, 2, 1, 0, 2], 1, 3),
    # La menor, más luminoso
    "noticias-2": (124, [[45, 48, 52], [41, 45, 48], [43, 47, 50], [40, 43, 47]], [0, 2, 1, 3, 0, 2, 4, 2], 1, 3),
    # Mi menor, más pausado
    "noticias-3": (110, [[40, 43, 47], [36, 40, 43], [38, 42, 45], [35, 39, 42]], [0, 1, 2, 1, 3, 2, 1, 2], 1, 3),
}


def main() -> None:
    DESTINO.mkdir(exist_ok=True)
    for nombre, args in PIEZAS.items():
        audio = componer(*args)
        estereo = np.stack([audio, np.roll(audio, int(0.012 * SR))], axis=1)  # algo de amplitud
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "a.wav"
            with wave.open(str(wav), "wb") as w:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(SR)
                w.writeframes((estereo * 32767).astype("<i2").tobytes())
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-b:a", "160k",
                            str(DESTINO / f"{nombre}.mp3")], check=True)
        print(f"{nombre}.mp3: {len(audio) / SR:.1f} s")


if __name__ == "__main__":
    main()
