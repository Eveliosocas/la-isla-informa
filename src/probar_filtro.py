"""Prueba el filtro de noticias de fuera de Canarias con casos de ejemplo. No publica ni guarda nada.

Gasta unos céntimos de IA. Útil tras cambiar las instrucciones de `redactar.py`.
"""

from __future__ import annotations

import sys

from .agrupar import Noticia
from .ajustes import ahora
from .fuentes import Articulo
from .redactar import redactar

# (¿debe publicarse?, titulares de medios distintos)
CASOS = [
    (False, ["Dos detenidos por el atraco a un banco en La Palma de Cervelló",
             "Los Mossos detienen a dos personas por el atraco de La Palma de Cervelló y recuperan 600.000 euros",
             "Detenidos dos atracadores de un banco en La Palma de Cervelló"]),
    (False, ["Hallan un cadáver en un edificio en llamas en La Palma del Condado",
             "Encuentran un cadáver tras el incendio de un edificio en La Palma del Condado, Huelva",
             "Un muerto en el incendio de un edificio en La Palma del Condado"]),
    (True, ["Al menos 45 muertos al descarrilar un tren de alta velocidad en Zaragoza",
            "Tragedia ferroviaria en Zaragoza: 45 fallecidos y más de cien heridos",
            "El Gobierno decreta tres días de luto por el accidente de tren de Zaragoza, con 45 muertos"]),
    (True, ["El 11076, Gordo de la Navidad 2026, cae casi íntegro en Aranda de Duero",
            "Lotería de Navidad 2026: el Gordo es el 11076",
            "El Gordo de Navidad, el 11076, vendido en Aranda de Duero"]),
    (True, ["Detenidos dos hombres por robar en viviendas de Los Llanos de Aridane, en La Palma",
            "La Guardia Civil detiene a dos personas por robos en casas en La Palma"]),
]


def main() -> None:
    fallos = 0
    for esperado, titulares in CASOS:
        noticia = Noticia([Articulo(titulo=t, resumen="", enlace="", medio=f"Medio {i}", grupo=f"grupo-{i}", fecha=ahora())
                           for i, t in enumerate(titulares, 1)])
        print(f"- {titulares[0]} (zona detectada: {noticia.isla})")
        datos = redactar(noticia)
        if datos:
            print(f"  Se publicaría [{datos['alcance']}, {datos['isla']}]: {datos['titular']}")
        if bool(datos) != esperado:
            fallos += 1
            print(f"  ❌ Se esperaba {'publicarla' if esperado else 'descartarla'}")
    print(f"{len(CASOS) - fallos} de {len(CASOS)} casos correctos.")
    sys.exit(1 if fallos else 0)


if __name__ == "__main__":
    main()
