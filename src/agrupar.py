"""Agrupa artículos que cuentan la misma noticia y comprueba si está confirmada.

Regla (ver «Fuentes y reglas de verificación»): una noticia está confirmada si
la publica una fuente oficial, o si la publican al menos dos medios de grupos
empresariales distintos.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .fuentes import Articulo

PALABRAS_VACIAS = set(
    """
    a al algo ante antes como con contra cual cuando de del desde donde durante e el ella ellas ellos en entre era es
    esa ese esta este esto estos estas fue han hay la las le les lo los mas mientras muy no o os para pero por que se
    segun ser si sin sobre su sus tambien tras un una uno unos unas y ya ha he hoy ayer tras sera son esta este
    """.split()
)

CANARIAS = [
    "canarias", "canario", "canaria", "canarios", "canarias7", "gran canaria", "tenerife", "lanzarote",
    "fuerteventura", "la palma", "la gomera", "el hierro", "la graciosa", "las palmas", "santa cruz",
    "cabildo", "arrecife", "puerto del rosario", "valverde", "san sebastian de la gomera", "la laguna",
]

# Municipios de fuera que se llaman como una isla o un municipio canario: se quitan del texto antes de
# buscar lugares, para que «La Palma de Cervelló» (Cataluña) no cuente como la isla de La Palma.
HOMONIMOS = re.compile(
    r"\b(?:la palma (?:del condado|de cervello)"
    r"|valverde (?:del camino|del fresno|del majano|de jucar|de leganes|de la vera|de la virgen|de merida|de llerena)"
    r"|la laguna de (?:duero|negrillos)|laguna de duero"
    r"|santa cruz de (?:mudela|la sierra|la zarza|bezana|moya|retamar|los canamos))\b"
)

ISLAS = {
    "Gran Canaria": ["gran canaria", "las palmas de gran canaria", "telde", "maspalomas"],
    "Tenerife": ["tenerife", "santa cruz de tenerife", "la laguna", "adeje", "arona"],
    "Lanzarote": ["lanzarote", "arrecife", "la graciosa"],
    "Fuerteventura": ["fuerteventura", "puerto del rosario", "corralejo"],
    "La Palma": ["la palma", "santa cruz de la palma", "los llanos"],
    "La Gomera": ["la gomera", "san sebastian de la gomera"],
    "El Hierro": ["el hierro", "valverde"],
}


def normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto.lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]+", " ", texto)


def texto_lugares(texto: str) -> str:
    """El texto normalizado, sin los municipios de fuera que se confunden con lugares canarios."""
    return f" {HOMONIMOS.sub(' ', normalizar(texto))} "


def palabras(texto: str) -> set[str]:
    return {p for p in normalizar(texto).split() if len(p) > 2 and p not in PALABRAS_VACIAS}


def parecido(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


SERVICIO = re.compile(
    r"\b(carreteras?|cortad[ao]s?|cortes? de (tráfico|carretera|agua|luz)|(TF|GC|LZ|FV|LP|LG|HI)-\d+|"
    r"atascos?|retenciones|guaguas?|titsa|tranvía|vuelos?|aeropuertos?|binter|"
    r"cancelad[oa]s?|desviad[oa]s?|retrasos?|barcos?|naviera|fred\.? olsen|naviera armas|trasmediterránea|"
    r"aemet|avisos?|prealertas?|alertas?|112)\b",
    re.I,
)


@dataclass
class Noticia:
    articulos: list[Articulo] = field(default_factory=list)
    _palabras: set[str] = field(default_factory=set)

    @property
    def grupos(self) -> set[str]:
        return {a.grupo for a in self.articulos if not a.verificador}

    @property
    def oficial(self) -> bool:
        return any(a.oficial for a in self.articulos)

    @property
    def confirmada(self) -> bool:
        return self.oficial or len(self.grupos) >= 2

    @property
    def texto(self) -> str:
        return " ".join(f"{a.titulo} {a.resumen}" for a in self.articulos)

    @property
    def de_canarias(self) -> bool:
        t = texto_lugares(self.texto)
        return any(f" {c} " in t for c in CANARIAS)

    @property
    def isla(self) -> str:
        t = texto_lugares(self.texto)
        cuenta = {isla: sum(t.count(f" {n} ") for n in nombres) for isla, nombres in ISLAS.items()}
        mejor = max(cuenta, key=cuenta.get)
        if cuenta[mejor] > 0:
            return mejor
        return "Canarias" if self.de_canarias else "España"

    @property
    def desmentida(self) -> bool:
        """Un verificador habla del tema: hay que revisarlo con más cuidado."""
        return any(a.verificador for a in self.articulos)

    def puntuacion(self) -> float:
        """Importancia estimada: cuántos medios la cuentan, si es de Canarias, si es oficial y si es reciente.

        Cuantos más medios distintos cubren una noticia, más gente la está leyendo.
        """
        medios = len(self.grupos)
        articulos = min(len(self.articulos), 20)
        # Aparece en varias búsquedas de Google Noticias (varias islas o temas): afecta a más gente.
        busquedas = len({a.extra.get("consulta") for a in self.articulos if a.extra.get("consulta")})
        fechas = [a.fecha for a in self.articulos if a.fecha]
        reciente = 0.0
        if fechas:
            horas = (datetime.now(timezone.utc) - max(fechas)).total_seconds() / 3600
            reciente = 3 if horas < 6 else 1 if horas < 12 else 0
        return (
            2 * medios
            + 0.5 * articulos
            + busquedas
            + (3 if self.oficial else 0)
            + (6 if self.de_canarias else 0)  # la cuenta es, ante todo, de Canarias
            + reciente
            + (5 if self.de_servicio() else 0)  # lo útil (carreteras, guaguas, vuelos, avisos) se comparte mucho
        )

    def de_servicio(self) -> bool:
        """Noticias útiles para el día a día: cortes de carretera, guaguas, vuelos, barcos y avisos."""
        return any(SERVICIO.search(a.titulo) for a in self.articulos)

    def clave(self) -> str:
        return " ".join(sorted(self._palabras))[:200]


def agrupar(articulos: list[Articulo], umbral: float = 0.5) -> list[Noticia]:
    noticias: list[Noticia] = []
    for art in articulos:
        p = palabras(art.titulo)
        if len(p) < 3:
            continue
        mejor, mejor_valor = None, 0.0
        for n in noticias:
            valor = parecido(p, n._palabras)
            if valor > mejor_valor:
                mejor, mejor_valor = n, valor
        if mejor and mejor_valor >= umbral:
            mejor.articulos.append(art)
            mejor._palabras |= p
        else:
            noticias.append(Noticia([art], set(p)))
    return noticias


def seleccionar(noticias: list[Noticia], ya_vistas: set[str], cuantas: int) -> list[Noticia]:
    """Las noticias confirmadas más relevantes que no se hayan propuesto antes."""
    candidatas = []
    for n in noticias:
        if not n.confirmada:
            continue
        if any(parecido(n._palabras, set(v.split())) >= 0.6 for v in ya_vistas):
            continue
        candidatas.append(n)
    candidatas.sort(key=lambda n: n.puntuacion(), reverse=True)
    return candidatas[: cuantas * 2]  # margen: la IA puede descartar algunas
