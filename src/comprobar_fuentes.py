"""Comprueba qué fuentes responden. Útil tras cambiar config/fuentes.yaml."""

from .fuentes import recoger_todo

if __name__ == "__main__":
    articulos = recoger_todo()
    print(f"\nTotal: {len(articulos)} artículos recientes.")
