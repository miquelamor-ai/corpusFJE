"""Posa cada matèria d'ESO sense cursos al seu PDF sota el nivell que li dona l'articulat del Decret 175/2022.

Per què existeix: en set matèries el PDF de l'annex no porta cursos ni a la taula de criteris ni als sabers, i els
fitxers del corpus tenien els criteris sota una clau (1r a 3r) i els sabers sota una altra («general»). Els
articles 9 i 10 del Decret diuen a quins cursos s'imparteix cada matèria:

    art. 9.1   de primer a tercer: … l) Tecnologia i Digitalització
    art. 9.5   els centres han d'oferir una Segona Llengua Estrangera al llarg dels tres cursos i també Cultura
               Clàssica […] en algun dels tres cursos
    art. 10.1  a quart: … b) Educació en Valors Cívics i Ètics
    art. 10.2  optatives de quart: … d) Cultura Clàssica e) Digitalització … i) Filosofia … n) Segona Llengua
               Estrangera o) Tecnologia

D'aquí surt la taula CURSOS. Una matèria que és tant de primer a tercer com de quart, amb un sol currículum, va a
«ESO_GEN» (cicle «gen» a l'identificador).

Ús (des de l'arrel del repositori):

    python curriculum/tools/cursos_eso_decret.py [--escriu]

Canvia la clau dels criteris, «nivell» i «nivell_norm» dels sabers i de «blocs_sabers», i la part de cicle dels
identificadors. No toca cap text. Escriu «meta.nota_cursos» amb l'article d'on surt.
"""
import json
import re
import sys
from pathlib import Path

ARREL = Path(__file__).resolve().parents[1]
NIVELL = {"ESO_C1": ("c13", "1r_3r", "ESO13"), "ESO_C2": ("c4", "4t", "ESO4"), "ESO_GEN": ("gen", "general", "ESOGEN")}
CURSOS = {
    "tecnologia_digital": ("ESO_C1", "Matèria de primer a tercer (Decret 175/2022, art. 9.1 i 9.3)."),
    "valors_civics": ("ESO_C2", "Matèria de quart (Decret 175/2022, art. 10.1)."),
    "digitalitzacio": ("ESO_C2", "Matèria optativa de quart (Decret 175/2022, art. 10.2)."),
    "filosofia": ("ESO_C2", "Matèria optativa de quart (Decret 175/2022, art. 10.2)."),
    "tecnologia": ("ESO_C2", "Matèria optativa de quart (Decret 175/2022, art. 10.2)."),
    "cultura_classica": ("ESO_GEN", "Matèria optativa que s'ofereix en algun curs de primer a tercer (Decret 175/2022, "
                                    "art. 9.5) i a quart (art. 10.2), amb un sol currículum."),
    "segon_llengua": ("ESO_GEN", "Matèria optativa que s'ofereix a tots els cursos (Decret 175/2022, art. 9.5, 9.6 i "
                                 "10.2), amb un sol currículum."),
}


def aplica(nom, escriu):
    clau, nota = CURSOS[nom]
    cicle, nivell, origen = NIVELL[clau]
    fitxer = ARREL / "eso" / nom / f"{nom}_eso.json"
    d = json.loads(fitxer.read_text(encoding="utf-8"))
    abans = {"criteris": sorted({k for c in d["competencies_especifiques"] for k in c["criteris_avaluacio"]}),
             "sabers": sorted({s["nivell_norm"] for s in d["sabers_items"]})}
    if len(abans["criteris"]) != 1 or len(abans["sabers"]) != 1:
        return {"fitxer": fitxer.name, "no_aplicat": f"el fitxer té més d'un nivell: {abans}"}
    canvi_id = lambda i: re.sub(r"^(eso\.[a-z0-9]+)\.(c13|c4|c12|c34|gen)\.", rf"\1.{cicle}.", i)
    for c in d["competencies_especifiques"]:
        (vella, criteris), = c["criteris_avaluacio"].items()
        for x in criteris:
            x["id"], x["clau_origen"] = canvi_id(x["id"]), origen
        c["criteris_avaluacio"] = {clau: criteris}
    for s in d["sabers_items"]:
        s["id"], s["nivell"], s["nivell_norm"] = canvi_id(s["id"]), nivell, clau
    for b in d.get("blocs_sabers", []):
        b["nivell_norm"] = clau
    d["meta"]["nota_cursos"] = nota + " El PDF de l'annex no porta cursos a la taula de criteris ni als sabers."
    v = d.get("_validacio", {})
    for k in ("criteris_no_trobats", "criteris_units_entre_pagines", "sabers_no_trobats"):
        if k in v:
            v[k] = [canvi_id(i) for i in v[k]]
    ids = [x["id"] for c in d["competencies_especifiques"] for x in c["criteris_avaluacio"][clau]] + [s["id"] for s in d["sabers_items"]]
    assert len(ids) == len(set(ids)), nom
    canviat = abans != {"criteris": [clau], "sabers": [clau]}
    if escriu:
        fitxer.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"fitxer": fitxer.name, "abans": abans, "ara": clau, "canviat": canviat, "escrit": escriu}


if __name__ == "__main__":
    for materia in CURSOS:
        print(json.dumps(aplica(materia, "--escriu" in sys.argv), ensure_ascii=False))
