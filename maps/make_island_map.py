#!/usr/bin/env python3
"""Dissolve Indonesia's provinces into the model's four regions.

Input : maps/source/geoBoundaries-IDN-ADM1_simplified.geojson
        geoBoundaries gbOpen IDN ADM1 (2017 boundaries), built from OpenStreetMap,
        Open Data Commons ODbL 1.0. Credit: "(c) OpenStreetMap contributors, via geoBoundaries".
        https://www.geoboundaries.org/api/current/gbOpen/IDN/ADM1/
Output: maps/indonesia_regions.geojson, with columns region, label_lon, label_lat.
        Region OTHER (Nusa Tenggara, Maluku, Papua) is kept as grey context.

Edit PROVINCE_TO_REGION to regroup, e.g. if West Nusa Tenggara (Lombok) joins JAVA.
Usage: python maps/make_island_map.py
"""
from pathlib import Path

import geopandas as gpd

HERE = Path(__file__).resolve().parent
SRC = HERE / "source/geoBoundaries-IDN-ADM1_simplified.geojson"
OUT = HERE / "indonesia_regions.geojson"

PROVINCE_TO_REGION = {
    # Java-Madura-Bali grid
    "ID-BT": "JAVA", "ID-JK": "JAVA", "ID-JB": "JAVA", "ID-JT": "JAVA",
    "ID-YO": "JAVA", "ID-JI": "JAVA", "ID-BA": "JAVA",
    # Sumatra, with Riau Islands and Bangka-Belitung
    "ID-AC": "SUMATRA", "ID-SU": "SUMATRA", "ID-SB": "SUMATRA", "ID-RI": "SUMATRA",
    "ID-KR": "SUMATRA", "ID-JA": "SUMATRA", "ID-BE": "SUMATRA", "ID-SS": "SUMATRA",
    "ID-BB": "SUMATRA", "ID-LA": "SUMATRA",
    # Kalimantan
    "ID-KB": "KALIMANTAN", "ID-KT": "KALIMANTAN", "ID-KS": "KALIMANTAN",
    "ID-KI": "KALIMANTAN", "ID-KU": "KALIMANTAN",
    # Sulawesi
    "ID-SA": "SULAWESI", "ID-GO": "SULAWESI", "ID-ST": "SULAWESI",
    "ID-SR": "SULAWESI", "ID-SN": "SULAWESI", "ID-SG": "SULAWESI",
}


def main():
    prov = gpd.read_file(SRC)
    prov["region"] = prov.shapeISO.map(PROVINCE_TO_REGION).fillna("OTHER")
    reg = prov.dissolve(by="region", as_index=False)[["region", "geometry"]]
    reg["geometry"] = reg.geometry.simplify(0.01, preserve_topology=True)
    # label point inside the largest island of each region (centroids can fall in the sea)
    pts = reg.geometry.apply(lambda g: max(getattr(g, "geoms", [g]), key=lambda p: p.area)
                             .representative_point())
    reg["label_lon"], reg["label_lat"] = pts.x.round(3), pts.y.round(3)
    reg.to_file(OUT, driver="GeoJSON")
    print(reg.drop(columns="geometry").to_string(index=False))
    print(f"Wrote {OUT} ({OUT.stat().st_size/1e6:.2f} MB)")


if __name__ == "__main__":
    main()
