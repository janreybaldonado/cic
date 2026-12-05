"""Canonical areas used to scope regional vacancy analytics to NIR."""

NIR_GEOGRAPHIES = {
    "negros island region": "Negros Island Region",
    "negros occidental": "Negros Occidental",
    "negros oriental": "Negros Oriental",
    "siquijor": "Siquijor",
    "bacolod city": "Bacolod City",
}


def canonical_nir_geography(value: str) -> str | None:
    return NIR_GEOGRAPHIES.get(value.strip().casefold())
