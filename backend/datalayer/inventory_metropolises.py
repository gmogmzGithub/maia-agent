"""Municipal membership from Metrópolis de México 2020, CONAPO, INEGI and SEDATU.

The CSV transcribes the statistical annex with state names used by Maia.
https://www.gob.mx/cms/uploads/sedatu/MM2020_06022024.pdf
"""

import csv
from functools import cache
from pathlib import Path

from datalayer.models import normalize_zone

STATE_ALIASES = {
    "coahuila de zaragoza": "coahuila",
    "mexico": "estado de mexico",
    "michoacan de ocampo": "michoacan",
    "queretaro de arteaga": "queretaro",
    "veracruz de ignacio de la llave": "veracruz",
}

MUNICIPALITY_ALIASES = {
    ("jalisco", "tlaquepaque"): "san pedro tlaquepaque",
    ("quintana roo", "playa del carmen"): "solidaridad",
}


@cache
def _metropolises():
    with Path(__file__).with_name("municipality_metropolises.csv").open(encoding="utf-8", newline="") as source:
        return {
            (normalize_zone(row["state"]), normalize_zone(row["municipality"])): row["metropolis"]
            for row in csv.DictReader(source)
        }


def municipality_metropolis(state, municipality):
    state = normalize_zone(state)
    state = STATE_ALIASES.get(state, state)
    municipality = normalize_zone(municipality)
    municipality = MUNICIPALITY_ALIASES.get((state, municipality), municipality)
    return _metropolises().get((state, municipality))
