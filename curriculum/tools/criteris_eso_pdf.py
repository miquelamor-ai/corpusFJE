"""Torna a extreure els criteris d'avaluació d'una matèria d'ESO del PDF oficial (Decret 175/2022, XTEC),
respectant les dues columnes de la taula (1r-3r i 4t), i posa un identificador fix a cada competència
específica, criteri i saber.

Per què existeix: l'extracció anterior llegia la taula de criteris línia a línia i barrejava les dues columnes
(criteris amb frases de l'altre curs, frases tallades, criteris de 4t comptats a 1r-3r). La verificació per
fragments no ho detectava.

Ús (des de l'arrel del repositori):

    python curriculum/tools/criteris_eso_pdf.py <carpeta amb els PDF> [--escriu] [materia ...]

Sense --escriu només informa. Els PDF no es desen al repositori: es baixen de
https://xtec.gencat.cat/web/.content/curriculum/eso/curriculum-175-2022/<Nom>.pdf

Cap text es genera: tot surt del PDF. Requereix PyMuPDF (fitz).
"""
import json
import re
import sys
import unicodedata
from datetime import date
from pathlib import Path

import fitz

ARREL = Path(__file__).resolve().parents[1]          # curriculum/

# carpeta i fitxer del corpus -> nom del PDF oficial
MATERIES = {
    "biologia_geologia": "Biologia-i-Geologia.pdf",
    "fisica_quimica": "Fisica-i-Quimica.pdf",
    "tecnologia_digital": "Tecnologia-i-Digitalitzacio.pdf",
}
CICLE = {"ESO_C1": "c13", "ESO_C2": "c4", "ESO_GEN": "gen"}
NUM = re.compile(r"^\s*(\d+)\.(\d+)\.?\s+")


def neteja(t):
    t = unicodedata.normalize("NFC", t).replace("­", "")
    t = re.sub(r"-\s*\n\s*", "-", t)                  # guió a final de línia: paraula composta, es conserva
    t = re.sub(r"\s*\n\s*", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def compacta(t):
    """Només lletres i xifres, per comparar textos sense que hi influeixin espais, salts ni puntuació."""
    t = unicodedata.normalize("NFC", str(t)).replace("’", "'").lower()
    return re.sub(r"[^\w]+", "", t)


def extreu(pdf_path):
    """Torna (competències {n: text}, criteris {'esq': [[ce, n, text, trossos]...], 'dre': [...]}, text compactat del PDF)."""
    pdf = fitz.open(pdf_path)
    cols = {"esq": [], "dre": []}
    ces, ce_actual, dins, tot = {}, None, False, []
    for p in pdf:
        blocs = sorted((b for b in p.get_text("blocks") if b[6] == 0), key=lambda b: (round(b[1]), b[0]))
        mig = p.rect.width / 2
        for x0, y0, x1, _y1, txt, *_ in blocs:
            pla = neteja(txt)
            if not pla or y0 > 750 or y0 < 60:        # capçalera i peu de pàgina
                continue
            tot.append(pla)
            m = re.match(r"^Compet[eè]ncia espec[ií]fica (\d+)$", pla)
            if m:
                ce_actual, dins = int(m.group(1)), False
                continue
            if ce_actual and ce_actual not in ces and x0 < 100 and x1 > 400:
                ces[ce_actual] = pla
                continue
            if re.match(r"^Criteris (d.)?avaluaci[oó]$", pla):
                dins = True
                continue
            if pla == "Sabers":
                dins, ce_actual = False, None
                continue
            if not dins or re.match(r"^(1r|4t)\b", pla):
                continue
            if x0 < 100 and (x1 - x0) > 380 and not NUM.match(pla):   # paràgraf a tota amplada: s'acaba la taula
                dins = False
                continue
            col = "esq" if x0 < mig - 20 else "dre"
            m = NUM.match(pla)
            if m:
                cols[col].append([int(m.group(1)), int(m.group(2)), pla[m.end():], 1])
            elif cols[col]:
                cols[col][-1][2] += " " + pla          # la cel·la continua a la pàgina següent
                cols[col][-1][3] += 1
    return ces, cols, compacta(" ".join(tot))


def aplica(nom, pdf_dir, escriu):
    fitxer = ARREL / "eso" / nom / f"{nom}_eso.json"
    dades = json.loads(fitxer.read_text(encoding="utf-8"))
    codi = dades["meta"]["codi_area"].lower()
    ces, cols, tot = extreu(Path(pdf_dir) / MATERIES[nom])
    informe = {"materia": nom, "avisos": []}

    abans = {k: sum(len(c["criteris_avaluacio"].get(k, [])) for c in dades["competencies_especifiques"])
             for k in ("ESO_C1", "ESO_C2")}
    origen = {"ESO_C1": "ESO13", "ESO_C2": "ESO4"}
    for c in dades["competencies_especifiques"]:
        for k, v in c["criteris_avaluacio"].items():
            if v and v[0].get("clau_origen"):
                origen[k] = v[0]["clau_origen"]

    units = []
    for c in dades["competencies_especifiques"]:
        n = int(re.sub(r"\D", "", c["codi"]))
        c["id"] = f"eso.{codi}.ce{n}"
        if n not in ces:
            informe["avisos"].append(f"CE{n}: no trobada al PDF")
        elif compacta(ces[n]) != compacta(c["text"]):
            if compacta(c["text"]).startswith(compacta(ces[n])):
                c["text"] = ces[n]
                informe["avisos"].append(f"CE{n}: el text del corpus arrossegava text de la taula de criteris; corregit amb el del PDF")
            else:
                informe["avisos"].append(f"CE{n}: el text del corpus no és idèntic al del PDF (no s'ha tocat)")
        nous = {}
        for clau, col in (("ESO_C1", "esq"), ("ESO_C2", "dre")):
            items = [x for x in cols[col] if x[0] == n]
            if [x[1] for x in items] != list(range(1, len(items) + 1)):
                informe["avisos"].append(f"CE{n} {clau}: numeració no correlativa {[x[1] for x in items]}")
            nous[clau] = [{"id": f"eso.{codi}.{CICLE[clau]}.ca{n}.{m}", "codi": f"CA{n}.{m}", "text": t,
                           "clau_origen": origen[clau]} for _, m, t, _k in items]
            units += [f"eso.{codi}.{CICLE[clau]}.ca{n}.{m}" for _, m, _t, k in items if k > 1]
        c["criteris_avaluacio"] = {k: v for k, v in nous.items() if v or k in c["criteris_avaluacio"]}

    despres = {k: sum(len(c["criteris_avaluacio"].get(k, [])) for c in dades["competencies_especifiques"])
               for k in ("ESO_C1", "ESO_C2")}

    # Sabers: no es toquen. S'hi posa l'identificador i es comprova que la frase sencera surt al PDF.
    blocs, ordre, no_trobats = {}, {}, []
    for s in dades.get("sabers_items", []):
        cicle = CICLE.get(s.get("nivell_norm"), "gen")
        clau_bloc = (cicle, s.get("bloc"))
        if clau_bloc not in blocs:
            blocs[clau_bloc] = sum(1 for b in blocs if b[0] == cicle) + 1
        ordre[clau_bloc] = ordre.get(clau_bloc, 0) + 1
        s["id"] = f"eso.{codi}.{cicle}.s.b{blocs[clau_bloc]:02d}.{ordre[clau_bloc]:02d}"
        if compacta(s["text"]) not in tot:
            no_trobats.append(s["id"])
    ids = [s["id"] for s in dades.get("sabers_items", [])]
    if len(ids) != len(set(ids)):
        informe["avisos"].append("identificadors de saber repetits")
    crit_no = [x["id"] for c in dades["competencies_especifiques"] for v in c["criteris_avaluacio"].values()
               for x in v if compacta(x["text"]) not in tot and x["id"] not in units]

    dades["_validacio"] = {
        "metode": "frase sencera present al PDF oficial (criteris extrets per columnes amb PyMuPDF)",
        "data": date.today().isoformat(),
        "criteris": sum(despres.values()),
        "criteris_no_trobats": crit_no,
        "criteris_units_entre_pagines": units,
        "sabers": len(ids),
        "sabers_no_trobats": no_trobats,
    }
    dades["meta"]["metode_extraccio"] = ("criteris: PyMuPDF per columnes (curriculum/tools/criteris_eso_pdf.py); "
                                         "resta: pdfplumber (mecanic) + regex (deterministic) — 0 IA generativa")
    informe.update(criteris_abans=abans, criteris_despres=despres, criteris_no_trobats=crit_no, criteris_units_entre_pagines=units,
                   sabers=len(ids), sabers_no_trobats=no_trobats)
    if escriu:
        fitxer.write_text(json.dumps(dades, ensure_ascii=False, indent=2), encoding="utf-8")
    return informe


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--escriu"]
    if not args:
        sys.exit(__doc__)
    for materia in (args[1:] or list(MATERIES)):
        print(json.dumps(aplica(materia, args[0], "--escriu" in sys.argv), ensure_ascii=False, indent=1))
