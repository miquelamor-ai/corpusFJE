"""Refà sencer el fitxer d'una matèria d'ESO a partir del PDF oficial (Decret 175/2022, XTEC): competències
específiques, criteris d'avaluació i sabers, amb identificador fix.

Per què existeix: alguns fitxers del corpus no venien del PDF (el seu «meta» ho deia: «contingut basat en el
coneixement del Decret»). Cap competència, criteri ni saber coincidia amb el text oficial. `criteris_eso_pdf.py`
només substitueix criteris i no pot arreglar-los; aquesta eina escriu el fitxer de cap i de nou.

Ús (des de l'arrel del repositori):

    python curriculum/tools/materia_eso_pdf.py <carpeta amb els PDF> [--escriu] [fitxer ...]

Sense --escriu només informa. Els PDF no es desen al repositori: es baixen de
https://xtec.gencat.cat/web/.content/curriculum/eso/curriculum-175-2022/<Nom>.pdf

Cap text es genera: tot surt del PDF. L'única cosa que es conserva del fitxer anterior és «meta.descripcio»,
que és un text editorial del corpus i no surt del PDF («meta.nota_descripcio» ho diu). Requereix PyMuPDF (fitz).

Competències i criteris: els llegeix `criteris_eso_pdf.extreu` (per columnes). Les claus de nivell surten de la
capçalera de la taula; si la taula no en té, de la configuració de la matèria (MATERIES).

Sabers: l'apartat «Sabers» del PDF té aquesta forma, i l'eina la segueix línia a línia:

    títol en negreta amb cursos («Primer i segon curs», «… (cursos de 1r a 3r)»)   -> nivell
    títol en negreta («A. Reptes del món actual»)                                   -> bloc
    paràgraf sense marca sota el bloc                                               -> introducció del bloc
    línia que comença amb «●»                                                       -> subapartat
    línia que comença amb «-»                                                       -> saber

A cada saber se li treu el punt final, com a la resta del corpus. «academic_avancat» és cert quan el text del
saber porta la marca «(*)» del PDF (a Matemàtiques de 4t). Un guió sagnat sota un altre guió (sense «●»
entremig) atura la matèria: l'eina no l'entén.

Mode --sabers: per a les matèries que ja venien del PDF (les de `criteris_eso_pdf.MATERIES` que aquesta eina no
refà senceres), torna a extreure només els sabers i deixa competències i criteris com són. L'extracció anterior
dels sabers llegia el text seguit i en algunes matèries enganxava el títol del subapartat o del bloc següent al
final d'un saber, posava sabers sota un bloc que no era el seu o perdia el subapartat i el curs.

    python curriculum/tools/materia_eso_pdf.py <carpeta amb els PDF> --sabers [--escriu] [materia ...]

Identificadors: els mateixos de `criteris_eso_pdf.py`.

    competència   eso.<codi>.ce<n>
    criteri       eso.<codi>.<cicle>.ca<n>.<m>
    saber         eso.<codi>.<cicle>.s.b<NN>.<NN>   (bloc per ordre dins del cicle, i ordre dins del bloc)
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parent))
from criteris_eso_pdf import ARREL, CICLE, FI_FRASE, NIVELLS, compacta, cursos, extreu  # noqa: E402

# fitxer del corpus (carpeta/nom sense «_eso.json») -> PDF, codi de l'identificador i clau de nivell quan el
# PDF no porta cursos (ni a la taula de criteris ni als sabers)
MATERIES = {
    "angles/angles": {"pdf": "Llengua-estrangera.pdf", "codi": "ANG"},
    "ciencies_socials/ciencies_socials": {"pdf": "Ciencies-Socials.-Geografia-i-Historia.pdf", "codi": "CSGH"},
    "educacio_visual_plastica/educacio_visual_plastica": {"pdf": "Educacio-Plastica-Visual-i-Audiovisual.pdf", "codi": "EVP"},
    "llengua_catalana/llengua_catalana": {
        "pdf": "Aranes.Castella.-Catala.pdf", "codi": "LCL",
        "nota": "El PDF oficial és un de sol per a Aranès i Literatura a l'Aran, Llengua Castellana i Literatura i "
                "Llengua Catalana i Literatura: les competències, els criteris i els sabers són els mateixos."},
    "llengua_castellana/llengua_castellana": {
        "pdf": "Aranes.Castella.-Catala.pdf", "codi": "LCE",
        "nota": "El PDF oficial és un de sol per a Aranès i Literatura a l'Aran, Llengua Castellana i Literatura i "
                "Llengua Catalana i Literatura: les competències, els criteris i els sabers són els mateixos. "
                "El text oficial és en català."},
    "emprenedoria/emprenedoria": {
        "pdf": "Emprenedoria-4t.pdf", "codi": "EMP", "clau": "ESO_C2",
        "nota": "Matèria optativa de 4t. La XTEC publica un altre PDF per a l'optativa de 1r a 3r, amb competències "
                "diferents: és a emprenedoria_1r3r_eso.json."},
    "emprenedoria/emprenedoria_1r3r": {
        "pdf": "Emprenedoria-1r-3r.pdf", "codi": "EMP13", "clau": "ESO_C1", "area_materia": "Emprenedoria (1r a 3r)",
        "nota": "Matèria optativa de 1r a 3r. La de 4t té competències diferents: és a emprenedoria_eso.json."},
}

NIVELL_DE = {"ESO_C1": "1r_3r", "ESO_C2": "4t", "ESO_2N": "2n", "ESO_4T": "4t", "ESO_GEN": "general"}
ORDINALS_LLETRA = {"primer": "1r", "segon": "2n", "tercer": "3r", "quart": "4t"}
MARQUES = "●•\uf0b7"                                # marca de subapartat (la segona forma és de la font Symbol)
BASE_URL = "https://xtec.gencat.cat/web/.content/curriculum/eso/curriculum-175-2022/"


def uneix(a, b):
    """Uneix dues línies del PDF: el guió a final de línia és d'una paraula composta i es conserva."""
    a, b = a.rstrip(), b.strip()
    return a + b if a.endswith("-") and len(a) > 1 else (a + " " + b if a else b)


def linies_de_sabers(pdf_path):
    """Línies visuals de l'apartat «Sabers»: [pàgina, x, y, text, negreta]. Els trossos d'una mateixa línia (el
    guió i el text, o un mot en cursiva) s'ajunten."""
    out, dins = [], False
    for np, p in enumerate(fitz.open(pdf_path)):
        trossos = []
        for b in p.get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                sp = [s for s in l["spans"] if s["text"].strip()]
                if sp and 60 <= l["bbox"][1] <= 750:
                    trossos.append([l["bbox"][1], l["bbox"][0], "".join(s["text"] for s in l["spans"]).strip(),
                                    "Bold" in sp[0]["font"]])
        trossos.sort()
        files = []
        for t in trossos:
            if files and abs(t[0] - files[-1][0][0]) < 3:
                files[-1].append(t)
            else:
                files.append([t])
        for f in files:
            f.sort(key=lambda t: t[1])
            text = re.sub(r"\s+", " ", " ".join(t[2] for t in f)).strip()
            if text == "Sabers" and f[0][3]:
                dins = True
                continue
            if dins:
                out.append([np, f[0][1], f[0][0], text, f[0][3]])
    return out


def clau_de_titol(text):
    """«Primer i segon curs» -> ESO_2N; «Expressió Artística (matèria optativa de 4t)» -> ESO_C2; si el títol
    no és de cursos, None."""
    m = re.search(r"\(([^)]*)\)\s*$", text)
    dins = m.group(1) if m else text
    t = " ".join(ORDINALS_LLETRA.get(w, w) for w in re.findall(r"\w+", dins.lower()))
    mots = t.split()
    if not any(w in ("1r", "2n", "3r", "4t") for w in mots):
        return None
    if not all(w in ("1r", "2n", "3r", "4t", "i", "a", "de", "d", "curs", "cursos", "optativa", "matèria", "eso") for w in mots):
        return None
    return NIVELLS.get(cursos(t), (None,))[0] or "?"


def extreu_sabers(pdf_path, clau_defecte):
    """Torna (items, blocs, text sencer de l'apartat, avisos)."""
    items, blocs, avisos, tot = [], [], [], []
    clau, bloc, sub, actual = clau_defecte, None, None, None   # actual: ["titol"|"sub"|"item"|"par", objecte, x, pàgina, y]
    for np, x, y, text, negreta in linies_de_sabers(pdf_path):
        tot.append(text)
        if negreta:
            if actual and actual[0] == "titol" and actual[3] == np and y - actual[4] < 16:
                actual[1]["bloc"] = uneix(actual[1]["bloc"], text)          # títol de dues línies
                actual[4] = y
                continue
            k = clau_de_titol(text)
            if k:
                if k == "?":
                    avisos.append(f"títol de cursos no previst: «{text}»")
                clau, bloc, sub, actual = k, None, None, None
                continue
            bloc = {"nivell_norm": clau, "bloc": text, "introduccio": None}
            blocs.append(bloc)
            sub, actual = None, ["titol", bloc, x, np, y]
            continue
        if bloc is None:                                # paràgrafs generals abans del primer bloc
            continue
        if text[0] in MARQUES:
            sub = {"text": text.lstrip(MARQUES + " ").strip()}
            actual = ["sub", sub, x, np, y]
            continue
        if text == "-" or text.startswith("- "):
            if actual and actual[0] == "item" and actual[3] == np and x - actual[2] > 10 and not actual[5]:
                avisos.append(f"guió sagnat sota un altre guió: «{text[:60]}»")
            if clau is None:
                avisos.append(f"saber sense nivell: «{text[:60]}»")
            item = {"nivell": NIVELL_DE.get(clau), "bloc": bloc, "sub": sub, "text": text[1:].strip(), "nivell_norm": clau}
            items.append(item)
            actual = ["item", item, x, np, y, sub is not None]
            continue
        if actual and actual[0] == "item" and (actual[3] != np or 10 < x - actual[2] < 30):
            actual[1]["text"] = uneix(actual[1]["text"], text)
        elif actual and actual[0] == "sub" and x - actual[2] > 10:
            actual[1]["text"] = uneix(actual[1]["text"], text)
        elif actual and actual[0] == "par" and abs(x - actual[2]) < 6:
            actual[1][actual[5]] = uneix(actual[1][actual[5]], text)
        elif sub is None and not any(i["bloc"] is bloc for i in items):
            bloc["introduccio"] = text
            actual = ["par", bloc, x, np, y, "introduccio"]
        else:
            avisos.append(f"paràgraf sense marca enmig dels sabers (no s'ha desat com a saber): «{text[:80]}»")
            actual = None
    for b in blocs:
        b["bloc"] = b["bloc"].rstrip(".")               # alguns títols de bloc porten punt final i d'altres no
    return items, blocs, re.sub(r"\s+", " ", " ".join(tot)).strip(), avisos


def sense_punt(t):
    return t[:-1].rstrip() if t.endswith(".") and not t.endswith(("etc.", "...")) else t


def refes(nom, pdf_dir, escriu):
    cfg = MATERIES[nom]
    fitxer = ARREL / "eso" / f"{nom}_eso.json"
    pdf_path = Path(pdf_dir) / cfg["pdf"]
    codi = cfg["codi"].lower()
    informe = {"fitxer": fitxer.name, "pdf": cfg["pdf"], "avisos": [], "escrit": False}
    vell = json.loads(fitxer.read_text(encoding="utf-8")) if fitxer.exists() else {}
    vell_meta = vell.get("meta") or json.loads(
        (fitxer.parent / (fitxer.parent.name + "_eso.json")).read_text(encoding="utf-8"))["meta"]

    # --- competències i criteris ---
    ces, caps, crits, tot, avisos = extreu(pdf_path)
    informe["avisos"] += avisos
    cap = []
    if caps:
        cap = list(caps[min(caps)])
        if set(caps) != set(ces) or len({tuple(cursos(x) for x in c) for c in caps.values()}) > 1:
            informe["no_aplicat"] = "la capçalera de la taula de criteris no és la mateixa a totes les competències"
            return informe
        if len(cap) > 2 or any(cursos(c) not in NIVELLS for c in cap):
            informe["no_aplicat"] = f"capçalera no prevista: {cap}"
            return informe
        cols = [NIVELLS[cursos(c)] for c in cap]
    elif cfg.get("clau"):
        cols = [(cfg["clau"], CICLE[cfg["clau"]])]
    else:
        informe["no_aplicat"] = "taula de criteris sense capçalera i matèria sense clau de nivell a la configuració"
        return informe
    if sorted(ces) != list(range(1, len(ces) + 1)):
        informe["avisos"].append(f"competències no correlatives: {sorted(ces)}")

    comps, units, sense_final = [], [], []
    for n in sorted(ces):
        criteris = {}
        for i, (clau, cicle) in enumerate(cols):
            its = [c for c in crits if c[0] == n and c[4] == i]
            if [c[1] for c in its] != list(range(1, len(its) + 1)) or not its:
                informe["avisos"].append(f"CE{n} {clau}: numeració no correlativa {[c[1] for c in its]}")
            criteris[clau] = [{"id": f"eso.{codi}.{cicle}.ca{n}.{m}", "codi": f"CA{n}.{m}", "text": t,
                               "clau_origen": "ESO" + cicle[1:]} for _, m, t, _k, _c in its]
            units += [f"eso.{codi}.{cicle}.ca{n}.{m}" for _, m, _t, k, _c in its if k > 1]
            sense_final += [f"eso.{codi}.{cicle}.ca{n}.{m}" for _, m, t, _k, _c in its if not FI_FRASE.search(t)]
        comps.append({"id": f"eso.{codi}.ce{n}", "codi": f"CE{n}", "text": ces[n], "criteris_avaluacio": criteris})
    orfes = [c for c in crits if c[0] not in ces or c[4] >= len(cols)]
    if orfes:
        informe["avisos"].append(f"{len(orfes)} criteris sense competència o columna")

    # --- sabers ---
    items, blocs, text_sabers, avisos = extreu_sabers(pdf_path, cfg.get("clau"))
    informe["avisos"] += avisos
    num_bloc, ordre, sabers_items = {}, {}, []
    for b in blocs:
        cicle = CICLE.get(b["nivell_norm"], "gen")
        num_bloc[id(b)] = (cicle, sum(1 for k in num_bloc.values() if k[0] == cicle) + 1)
    for it in items:
        cicle, nb = num_bloc[id(it["bloc"])]
        ordre[(cicle, nb)] = ordre.get((cicle, nb), 0) + 1
        sabers_items.append({
            "id": f"eso.{codi}.{cicle}.s.b{nb:02d}.{ordre[(cicle, nb)]:02d}",
            "nivell": it["nivell"], "nivell_norm": it["nivell_norm"], "bloc": it["bloc"]["bloc"],
            "subapartat": sense_punt(it["sub"]["text"]) if it["sub"] else None,
            "text": sense_punt(it["text"]), "academic_avancat": "(*)" in it["text"]})
    buits = [b["bloc"] for b in blocs if not any(i["bloc"] is b for i in items)]
    if buits:
        informe["avisos"].append(f"blocs sense cap saber: {buits}")

    no_crit = [c["id"] for k in comps for v in k["criteris_avaluacio"].values() for c in v
               if compacta(c["text"]) not in tot and c["id"] not in units]
    no_sab = [s["id"] for s in sabers_items if compacta(s["text"]) not in tot]
    ncrit = {clau: sum(len(k["criteris_avaluacio"][clau]) for k in comps) for clau, _ in cols}

    meta = {
        "familia": "lomloe", "etapa": "eso",
        "area_materia": cfg.get("area_materia", vell_meta.get("area_materia")),
        "codi_area": cfg["codi"], "decret": "175/2022", "data_decret": "2022-09-27",
        "font": f"PDF oficial XTEC: {cfg['pdf']}", "font_url": BASE_URL + cfg["pdf"],
        "font_referencia": "https://xtec.gencat.cat/ca/curriculum/eso/",
        "metode_extraccio": "PyMuPDF (curriculum/tools/materia_eso_pdf.py): criteris per columnes, sabers línia a línia "
                            "— 0 IA generativa",
        "versio_schema": "1.2", "data_generacio": date.today().isoformat(),
    }
    if cfg.get("nota"):
        meta["nota_estructura"] = cfg["nota"]
    if vell_meta.get("descripcio"):
        meta["descripcio"] = vell_meta["descripcio"]
        meta["nota_descripcio"] = ("Text editorial del corpus, anterior a l'extracció del PDF oficial i no revisat "
                                   "contra aquest. No és text del Decret.")
    dades = {
        "meta": meta,
        "competencies_especifiques": comps,
        "blocs_sabers": [{"nivell_norm": b["nivell_norm"], "bloc": b["bloc"], "introduccio": b["introduccio"]} for b in blocs],
        "sabers": [{"cicle": "general", "contingut": text_sabers}],
        "sabers_items": sabers_items,
        "te_sabers": bool(sabers_items),
        "_validacio": {
            "metode": "fitxer refet sencer des del PDF oficial; frase sencera de cada criteri i de cada saber present al PDF",
            "data": date.today().isoformat(), "pdf": cfg["pdf"], "capcalera_columnes": cap,
            "competencies": len(comps), "criteris": sum(ncrit.values()), "criteris_no_trobats": no_crit,
            "criteris_units_entre_pagines": units, "sabers": len(sabers_items), "sabers_no_trobats": no_sab,
        },
    }
    informe.update(
        competencies=len(comps), capcalera=cap or "(sense capçalera)", criteris=ncrit,
        criteris_no_trobats=no_crit, criteris_units_entre_pagines=units, criteris_sense_punt_final=sense_final,
        sabers={k: sum(1 for s in sabers_items if s["nivell_norm"] == k) for k in dict.fromkeys(s["nivell_norm"] for s in sabers_items)},
        blocs=len(blocs), subapartats=len({(s["nivell_norm"], s["bloc"], s["subapartat"]) for s in sabers_items if s["subapartat"]}),
        sabers_no_trobats=no_sab,
        abans={"competencies": len(vell.get("competencies_especifiques", [])), "sabers": len(vell.get("sabers_items", []))})
    if escriu:
        fitxer.write_text(json.dumps(dades, ensure_ascii=False, indent=2), encoding="utf-8")
        informe["escrit"] = True
    return informe


def refes_sabers(nom, pdf_dir, escriu):
    """Torna a extreure només els sabers d'una matèria que ja venia del PDF. No toca competències ni criteris."""
    import criteris_eso_pdf as crit
    fitxer = ARREL / "eso" / nom / f"{nom}_eso.json"
    dades = json.loads(fitxer.read_text(encoding="utf-8"))
    codi = dades["meta"]["codi_area"].lower()
    vells = dades.get("sabers_items", [])
    claus = sorted({s["nivell_norm"] for s in vells})
    pdf_path = Path(pdf_dir) / crit.MATERIES[nom]
    informe = {"fitxer": fitxer.name, "pdf": crit.MATERIES[nom], "escrit": False}
    # sense títols de cursos al PDF, els sabers es queden sota la clau única que ja tenia el fitxer
    items, blocs, _text, avisos = extreu_sabers(pdf_path, claus[0] if len(claus) == 1 else None)
    informe["avisos"] = avisos
    if any(i["nivell_norm"] is None or i["nivell_norm"] == "?" for i in items):
        informe["no_aplicat"] = "hi ha sabers sense nivell: el PDF no porta títols de cursos i el fitxer en té més d'un"
        return informe
    tot = extreu(pdf_path)[3]                           # text del PDF sense capçaleres ni peus de pàgina
    num_bloc, ordre, nous = {}, {}, []
    for b in blocs:
        cicle = CICLE.get(b["nivell_norm"], "gen")
        num_bloc[id(b)] = (cicle, sum(1 for k in num_bloc.values() if k[0] == cicle) + 1)
    for it in items:
        cicle, nb = num_bloc[id(it["bloc"])]
        ordre[(cicle, nb)] = ordre.get((cicle, nb), 0) + 1
        nous.append({
            "id": f"eso.{codi}.{cicle}.s.b{nb:02d}.{ordre[(cicle, nb)]:02d}",
            "nivell": NIVELL_DE.get(it["nivell_norm"]), "nivell_norm": it["nivell_norm"], "bloc": it["bloc"]["bloc"],
            "subapartat": sense_punt(it["sub"]["text"]) if it["sub"] else None,
            "text": sense_punt(it["text"]), "academic_avancat": "(*)" in it["text"]})
    clau = lambda s: (s.get("id"), s["nivell_norm"], s["bloc"], s["subapartat"], s["text"])
    canviats = sum(1 for a, b in zip(vells, nous) if clau(a) != clau(b)) + abs(len(vells) - len(nous))
    ids_vells = {s.get("id"): compacta(s["text"]) for s in vells}
    mateix_id_altre_text = [s["id"] for s in nous if s["id"] in ids_vells and ids_vells[s["id"]] != compacta(s["text"])]
    informe["academic_avancat"] = [sum(1 for s in vells if s.get("academic_avancat")), sum(1 for s in nous if s["academic_avancat"])]
    no_trobats = [s["id"] for s in nous if compacta(s["text"]) not in tot]
    informe.update(
        sabers_abans=len(vells), sabers_ara=len(nous), sabers_canviats=canviats,
        blocs_abans=len({(s["nivell_norm"], s["bloc"]) for s in vells}), blocs_ara=len(blocs),
        subapartats_abans=len({(s["nivell_norm"], s["bloc"], s["subapartat"]) for s in vells if s["subapartat"]}),
        subapartats_ara=len({(s["nivell_norm"], s["bloc"], s["subapartat"]) for s in nous if s["subapartat"]}),
        nivells_abans=claus, nivells_ara=sorted({s["nivell_norm"] for s in nous}),
        ids_que_ara_son_un_altre_saber=len(mateix_id_altre_text), sabers_no_trobats=no_trobats)
    surt = {}
    for k, v in dades.items():                          # es conserva l'ordre de les claus del fitxer
        if k == "sabers_items":
            surt["blocs_sabers"] = [{"nivell_norm": b["nivell_norm"], "bloc": b["bloc"], "introduccio": b["introduccio"]} for b in blocs]
            surt[k] = nous
        elif k != "blocs_sabers":
            surt[k] = v
    surt["te_sabers"] = bool(nous)
    surt["_validacio"].update(sabers=len(nous), sabers_no_trobats=no_trobats, pdf=crit.MATERIES[nom],
                              sabers_metode="sabers tornats a extreure línia a línia (curriculum/tools/materia_eso_pdf.py --sabers)",
                              sabers_data=date.today().isoformat())
    if escriu:
        fitxer.write_text(json.dumps(surt, ensure_ascii=False, indent=2), encoding="utf-8")
        informe["escrit"] = True
    return informe


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a not in ("--escriu", "--sabers")]
    if not args:
        sys.exit(__doc__)
    if "--sabers" in sys.argv:
        import criteris_eso_pdf as crit
        meves = {n.split("/")[1] for n in MATERIES}
        for nom in [n for n in crit.MATERIES if n not in meves and (not args[1:] or n in args[1:])]:
            print(json.dumps(refes_sabers(nom, args[0], "--escriu" in sys.argv), ensure_ascii=False, indent=1))
        sys.exit()
    triats = [n for n in MATERIES if not args[1:] or n.split("/")[1] in args[1:]]
    for nom in triats:
        print(json.dumps(refes(nom, args[0], "--escriu" in sys.argv), ensure_ascii=False, indent=1))
