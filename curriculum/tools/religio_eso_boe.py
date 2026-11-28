"""Refà el fitxer de Religió Catòlica d'ESO a partir del text oficial del BOE.

El currículum de Religió Catòlica no forma part dels PDF del Decret 175/2022 de la XTEC: el fixa la Conferència
Episcopal i el publica la «Resolución de 21 de junio de 2022, de la Secretaría de Estado de Educación»
(BOE-A-2022-10452), annex III. El text oficial és en castellà i aquí es desa tal com és: no es tradueix
(«meta.llengua» ho diu). El fitxer anterior del corpus no en sortia.

Ús (des de l'arrel del repositori):

    python curriculum/tools/religio_eso_boe.py <BOE-A-2022-10452.xml> [--escriu]

L'XML es baixa de https://www.boe.es/diario_boe/xml.php?id=BOE-A-2022-10452 i no es desa al repositori.
Cap text es genera. De l'XML es llegeixen els paràgrafs de l'annex III en ordre:

    «Competencias específicas»: paràgrafs «n. text» (els paràgrafs d'explicació de cada competència no es desen)
    «Cursos primero y segundo» / «Cursos tercero y cuarto»                      -> ESO_2N (c12) / ESO_4T (c34)
    «Criterios de evaluación»: «Competencia específica n.» i criteris «n.m text»
    «Saberes básicos»: blocs «A. …» i sabers que comencen amb «−»

Identificadors: els mateixos de `criteris_eso_pdf.py`, amb codi «rel».
"""
import html
import json
import re
import sys
from datetime import date
from pathlib import Path

ARREL = Path(__file__).resolve().parents[1]
FITXER = ARREL / "eso" / "religio" / "religio_eso.json"
CURSOS = {"Cursos primero y segundo": ("ESO_2N", "c12", "2n"), "Cursos tercero y cuarto": ("ESO_4T", "c34", "4t")}
ID_BOE = "BOE-A-2022-10452"


def paragrafs(xml):
    """[(classe, text)] de l'annex III (ESO)."""
    ps = [(c, re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", t))).strip())
          for c, t in re.findall(r'<p class="([^"]*)">(.*?)</p>', xml, re.S)]
    ini = next(i for i, (c, t) in enumerate(ps) if c == "anexo_tit" and t == "Religión Católica de la Educación Secundaria Obligatoria")
    fi = next(i for i, (c, t) in enumerate(ps) if i > ini and c == "anexo_num")
    return ps[ini + 1:fi]


def refes(xml_path, escriu):
    ps = paragrafs(Path(xml_path).read_text(encoding="utf-8"))
    avisos, ces, crits, items, blocs = [], {}, [], [], []
    seccio, curs, ce, bloc = None, None, None, None
    for classe, t in ps:
        if classe == "centro_negrita":
            if t not in CURSOS:
                avisos.append(f"títol de cursos no previst: «{t}»")
            curs, seccio = CURSOS.get(t), None
            continue
        if classe == "centro_cursiva":
            seccio = t if t in ("Competencias específicas", "Criterios de evaluación", "Saberes básicos") else "fora"
            continue
        if seccio == "Competencias específicas" and curs is None:
            m = re.match(r"^(\d+)\. (.+)$", t)
            if m:
                ces[int(m.group(1))] = m.group(2)
        elif seccio == "Criterios de evaluación":
            m = re.match(r"^Competencia específica (\d+)\.$", t)
            if m:
                ce = int(m.group(1))
                continue
            m = re.match(r"^(\d+)\.(\d+)\.? (.+)$", t)
            if not m or int(m.group(1)) != ce:
                avisos.append(f"paràgraf de criteris no previst: «{t[:60]}»")
                continue
            crits.append((curs, ce, int(m.group(2)), m.group(3)))
        elif seccio == "Saberes básicos":
            if re.match(r"^[A-Z]\. ", t):
                bloc = {"curs": curs, "bloc": t}
                blocs.append(bloc)
            elif t.startswith("−") or t.startswith("-"):
                items.append((bloc, t[1:].strip()))
            else:
                avisos.append(f"paràgraf de sabers no previst: «{t[:60]}»")

    comps = []
    for n in sorted(ces):
        criteris = {}
        for clau, cicle, _ in CURSOS.values():
            its = [c for c in crits if c[0][0] == clau and c[1] == n]
            if [c[2] for c in its] != list(range(1, len(its) + 1)) or not its:
                avisos.append(f"CE{n} {clau}: numeració no correlativa {[c[2] for c in its]}")
            criteris[clau] = [{"id": f"eso.rel.{cicle}.ca{n}.{m}", "codi": f"CA{n}.{m}", "text": t, "clau_origen": "ESO" + cicle[1:]}
                              for _, _, m, t in its]
        comps.append({"id": f"eso.rel.ce{n}", "codi": f"CE{n}", "text": ces[n], "criteris_avaluacio": criteris})
    if sorted(ces) != list(range(1, len(ces) + 1)):
        avisos.append(f"competències no correlatives: {sorted(ces)}")

    num, ordre, sabers_items = {}, {}, []
    for b in blocs:
        cicle = b["curs"][1]
        num[id(b)] = (cicle, sum(1 for k in num.values() if k[0] == cicle) + 1)
    for b, t in items:
        cicle, nb = num[id(b)]
        ordre[(cicle, nb)] = ordre.get((cicle, nb), 0) + 1
        sabers_items.append({"id": f"eso.rel.{cicle}.s.b{nb:02d}.{ordre[(cicle, nb)]:02d}", "nivell": b["curs"][2],
                             "nivell_norm": b["curs"][0], "bloc": b["bloc"].rstrip("."), "subapartat": None,
                             "text": t[:-1] if t.endswith(".") else t, "academic_avancat": False})

    vell = json.loads(FITXER.read_text(encoding="utf-8")).get("meta", {}) if FITXER.exists() else {}
    meta = {
        "familia": "lomloe", "etapa": "eso", "area_materia": "Religió Catòlica", "codi_area": "REL", "llengua": "es",
        "decret": "Resolución de 21 de junio de 2022, de la Secretaría de Estado de Educación (" + ID_BOE + "), anexo III",
        "data_decret": "2022-06-21",
        "font": "BOE núm. 150, de 24 de juny de 2022: " + ID_BOE,
        "font_url": "https://www.boe.es/buscar/doc.php?id=" + ID_BOE,
        "nota_estructura": "El currículum de Religió Catòlica no és als PDF del Decret 175/2022: el publica el BOE. "
                           "El text oficial és en castellà i es desa sense traduir. Les competències són comunes a "
                           "tota l'etapa; criteris i sabers van per cursos (1r-2n i 3r-4t).",
        "metode_extraccio": "paràgrafs de l'XML del BOE (curriculum/tools/religio_eso_boe.py) — 0 IA generativa",
        "versio_schema": "1.2", "data_generacio": date.today().isoformat(),
    }
    if vell.get("descripcio"):
        meta["descripcio"] = vell["descripcio"]
        meta["nota_descripcio"] = ("Text editorial del corpus, anterior a l'extracció del text oficial i no revisat "
                                   "contra aquest. No és text del currículum.")
    ncrit = sum(len(v) for c in comps for v in c["criteris_avaluacio"].values())
    dades = {
        "meta": meta, "competencies_especifiques": comps,
        "blocs_sabers": [{"nivell_norm": b["curs"][0], "bloc": b["bloc"].rstrip("."), "introduccio": None} for b in blocs],
        "sabers_items": sabers_items, "te_sabers": bool(sabers_items),
        "_validacio": {"metode": "fitxer refet sencer des de l'XML oficial del BOE", "data": date.today().isoformat(),
                       "font": ID_BOE, "competencies": len(comps), "criteris": ncrit, "sabers": len(sabers_items)},
    }
    informe = {"fitxer": FITXER.name, "avisos": avisos, "competencies": len(comps), "criteris": ncrit,
               "sabers": len(sabers_items), "blocs": len(blocs), "escrit": False}
    if escriu and not avisos:
        FITXER.write_text(json.dumps(dades, ensure_ascii=False, indent=2), encoding="utf-8")
        informe["escrit"] = True
    return informe


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--escriu"]
    if not args:
        sys.exit(__doc__)
    print(json.dumps(refes(args[0], "--escriu" in sys.argv), ensure_ascii=False, indent=1))
