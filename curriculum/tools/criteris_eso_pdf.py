"""Torna a extreure els criteris d'avaluació d'una matèria d'ESO del PDF oficial (Decret 175/2022, XTEC),
respectant les columnes de la taula de criteris, i posa un identificador fix a cada competència específica,
criteri i saber.

Per què existeix: l'extracció anterior llegia la taula de criteris línia a línia i barrejava les columnes
(criteris amb frases de l'altre curs, frases tallades, criteris d'un cicle comptats a l'altre). La verificació
per fragments no ho detectava.

Ús (des de l'arrel del repositori):

    python curriculum/tools/criteris_eso_pdf.py <carpeta amb els PDF> [--escriu] [--forca] [materia ...]

Sense --escriu només informa. Els PDF no es desen al repositori: es baixen de
https://xtec.gencat.cat/web/.content/curriculum/eso/curriculum-175-2022/<Nom>.pdf

Cap text es genera: tot surt del PDF. Requereix PyMuPDF (fitz).

Columnes i nivells
------------------
La taula de criteris de cada competència pot tenir una fila de capçalera. L'eina la llegeix i assigna cada
columna a una clau de nivell del corpus i a un cicle de l'identificador:

    capçalera del PDF                           clau       cicle de l'id
    «1r, 2n i 3r», «Cursos de 1r a 3r»          ESO_C1     c13
    «4t», «Optativa de 4t»                      ESO_C2     c4
    «1r i 2n»                                   ESO_2N     c12
    «3r i 4t»                                   ESO_4T     c34
    (sabers sense cicles)                       ESO_GEN    gen

En general el cicle és «c» + primer i últim curs («c12», «c34») o «c» + curs si només n'hi ha un («c4»).
Una combinació de cursos que no surt en aquesta taula atura la matèria: no s'hi escriu res.

Si la taula no té capçalera (matèries d'una sola columna), els criteris es queden sota la clau que ja té el
fitxer del corpus, que ha de ser una de sola: el PDF no diu a la taula de quin curs són, i l'eina no ho dedueix.
Si la capçalera del PDF no correspon a les claus del fitxer, manen les del PDF i l'informe ho diu.

Taules de més de dues columnes, criteris sense número o fitxers amb criteris que no són objectes: l'eina no
escriu res i ho explica a l'informe.

Què no fa: no afegeix ni treu competències específiques i no reescriu els sabers. Si el nombre de competències
del corpus i el del PDF no coincideixen, o cap text de competència coincideix amb el del PDF, el fitxer no ve
d'aquest PDF: només s'escriu amb --forca, i els criteris de les competències que no són al corpus queden fora
(l'informe els compta).

La capçalera pot tenir més d'una línia i portar el nom de la matèria («Educació Plàstica, Visual i Audiovisual
(1r a 3r)» | «Expressió Artística (4t)»): només se'n llegeixen els cursos.

Sabers: el cicle de l'identificador surt de «nivell_norm». Si «nivell» i «nivell_norm» es contradiuen (a Música
hi ha sabers amb «nivell» 4t i «nivell_norm» ESO_C1), l'identificador segueix «nivell» i l'informe ho compta;
cap dels dos camps es modifica.

Comprovacions de l'informe: nombre de criteris abans i després per clau, numeració correlativa de cada
competència, criteris fets de més d'un bloc de text (units entre pàgines: cal llegir-los), criteris que no
acaben en punt (poden ser una frase tallada o una falta del PDF), competències amb text diferent del PDF i
sabers la frase sencera dels quals no surt al PDF.

Identificadors
--------------
    competència   eso.<codi_area>.ce<n>
    criteri       eso.<codi_area>.<cicle>.ca<n>.<m>
    saber         eso.<codi_area>.<cicle>.s.b<NN>.<NN>   (bloc per ordre d'aparició dins del cicle, i ordre dins del bloc)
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
# (a angles, ciencies_socials i educacio_visual_plastica el «meta.font» del corpus apuntava a una adreça que
#  no existeix; el nom d'aquí és el que publica la XTEC a la pàgina del currículum de l'ESO)
MATERIES = {
    "angles": "Llengua-estrangera.pdf",
    "biologia_geologia": "Biologia-i-Geologia.pdf",
    "ciencies_socials": "Ciencies-Socials.-Geografia-i-Historia.pdf",
    "cultura_classica": "Cultura-Classica.pdf",
    "digitalitzacio": "Digitalitzacio.pdf",
    "educacio_fisica": "Educacio-Fisica.pdf",
    "educacio_visual_plastica": "Educacio-Plastica-Visual-i-Audiovisual.pdf",
    "filosofia": "Filosofia.pdf",
    "fisica_quimica": "Fisica-i-Quimica.pdf",
    "llengua_castellana": "Aranes.Castella.-Catala.pdf",
    "llengua_catalana": "Aranes.Castella.-Catala.pdf",
    "matematiques": "Matematiques.pdf",
    "musica": "Musica.pdf",
    "segon_llengua": "Segona-Llengua-Estrangera.pdf",
    "tecnologia": "Tecnologia.pdf",
    "tecnologia_digital": "Tecnologia-i-Digitalitzacio.pdf",
    "valors_civics": "Educacio-en-Valors-Civics-i-Etics.pdf",
}
# Sense PDF assignat: emprenedoria (la XTEC en publica dos, «Emprenedoria-1r-3r» i «Emprenedoria-4t», i el fitxer
# del corpus no coincideix amb cap) i religio (no forma part dels PDF del Decret 175/2022).

# cursos de la capçalera -> (clau de nivell del corpus, cicle de l'identificador)
NIVELLS = {(1, 2, 3): ("ESO_C1", "c13"), (4,): ("ESO_C2", "c4"), (1, 2): ("ESO_2N", "c12"), (3, 4): ("ESO_4T", "c34")}
CICLE = {clau: cicle for clau, cicle in NIVELLS.values()} | {"ESO_GEN": "gen"}
# valor de «nivell» que correspon a cada «nivell_norm» dels sabers, i cicle quan es contradiuen
NIVELL_DE = {"ESO_C1": "1r_3r", "ESO_C2": "4t", "ESO_2N": "2n", "ESO_4T": "4t", "ESO_GEN": "general"}
CICLE_DE_NIVELL = {"1r_3r": "c13", "4t": "c4", "2n": "c12", "general": "gen"}
ORDINALS = {"1r": 1, "2n": 2, "3r": 3, "4t": 4}
NUM = re.compile(r"^\s*(\d+)\.(\d+)\.?\s+")
FI_FRASE = re.compile(r"[.!?:;]$|[.!?][»”\")]$")


def neteja(t):
    t = unicodedata.normalize("NFC", t).replace("­", "")
    t = re.sub(r"-\s*\n\s*", "-", t)                  # guió a final de línia: paraula composta, es conserva
    t = re.sub(r"\s*\n\s*", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def compacta(t):
    """Només lletres i xifres, per comparar textos sense que hi influeixin espais, salts ni puntuació."""
    t = unicodedata.normalize("NFC", str(t)).replace("’", "'").lower()
    return re.sub(r"[^\w]+", "", t)


def es_capcalera(pla):
    """Una fila de capçalera només té cursos i paraules d'enllaç: «1r, 2n i 3r», «Cursos de 1r a 3r Optativa de 4t»."""
    mots = re.findall(r"\w+", pla.lower())
    return bool(mots) and any(m in ORDINALS for m in mots) and all(
        m in ORDINALS or m in ("i", "a", "de", "cursos", "curs", "optativa") for m in mots)


def cursos(cella):
    """«1r i 2n» -> (1, 2); «Cursos de 1r a 3r» -> (1, 2, 3); «Optativa de 4t» -> (4,)."""
    mots = re.findall(r"\w+", cella.lower())
    ns = [ORDINALS[m] for m in mots if m in ORDINALS]
    if "a" in mots and len(ns) == 2:
        ns = list(range(ns[0], ns[1] + 1))
    return tuple(ns)


def trossos_de_capcalera(pagina, caixa):
    """Parteix un bloc de la capçalera en trossos [x central, y, text]: dins d'una línia, les paraules separades
    per un buit ample són d'una altra columna."""
    paraules = pagina.get_text("words", clip=fitz.Rect(caixa) + (-1, -1, 1, 1))
    trossos, anterior = [], None
    for w in sorted(paraules, key=lambda w: (w[5], w[6], w[0])):
        if anterior and (w[5], w[6]) == (anterior[5], anterior[6]) and w[0] - anterior[2] < 25:
            trossos[-1].append(w)
        else:
            trossos.append([w])
        anterior = w
    return [[(t[0][0] + t[-1][2]) / 2, t[0][1], " ".join(w[4] for w in t)] for t in trossos]


def celles(trossos):
    """Agrupa els trossos de la capçalera per columnes (x central semblant) i en torna el text, d'esquerra a dreta.
    Una capçalera pot tenir més d'una línia: «Educació Plàstica, Visual i Audiovisual» / «(1r a 3r)»."""
    columnes = []
    for t in sorted(trossos):
        if columnes and t[0] - columnes[-1][-1][0] < 80:
            columnes[-1].append(t)
        else:
            columnes.append([t])
    return [" ".join(t[2] for t in sorted(c, key=lambda t: (round(t[1]), t[0]))) for c in columnes]


def extreu(pdf_path):
    """Torna (competències {n: text}, capçaleres {n: [cel·les]}, criteris [[ce, m, text, trossos, columna]...],
    text compactat del PDF, avisos)."""
    pdf = fitz.open(pdf_path)
    ces, caps, crits, tot, avisos = {}, {}, [], [], []
    ce_actual, dins, llegint_ce, ncols = None, False, False, 1
    ultim = {}                                        # columna -> últim criteri (per unir cel·les entre pàgines)
    cap = None                                        # trossos de la capçalera de la taula que s'està llegint
    pag_ultim = None
    for np, p in enumerate(pdf):
        blocs = sorted((b for b in p.get_text("blocks") if b[6] == 0), key=lambda b: (round(b[1]), b[0]))
        mig = p.rect.width / 2
        for x0, y0, x1, y1, txt, *_ in blocs:
            pla = neteja(txt)
            if not pla or y0 > 750 or y0 < 60:        # capçalera i peu de pàgina
                continue
            tot.append(pla)
            m = re.match(r"^Compet[eè]ncia espec[ií]fica (\d+)$", pla)
            if m:
                ce_actual, dins, llegint_ce = int(m.group(1)), False, True
                if ce_actual in ces:
                    avisos.append(f"el PDF té dues vegades «Competència específica {ce_actual}»")
                    llegint_ce = False
                continue
            if re.match(r"^Criteris (d.)?avaluaci[oó]$", pla):
                dins, llegint_ce, ncols, ultim, cap = bool(ce_actual), False, 1, {}, []
                continue
            if pla == "Sabers":
                dins, ce_actual, llegint_ce = False, None, False
                continue
            if llegint_ce:                            # entre el títol de la competència i «Criteris d'avaluació»
                ces[ce_actual] = (ces[ce_actual] + " " + pla) if ce_actual in ces else pla
                continue
            if not dins:
                continue
            m = NUM.match(pla)
            ample = x0 < 100 and (x1 - x0) > 380
            if cap is not None and not m and (es_capcalera(pla) or not ample):
                cap += trossos_de_capcalera(p, (x0, y0, x1, y1))   # abans del primer criteri: fila de capçalera
                continue
            if es_capcalera(pla):                     # capçalera repetida al mig de la taula
                continue
            if cap is not None:                       # primer criteri (o paràgraf): la capçalera ja és sencera
                if cap and m:
                    caps[ce_actual] = celles(cap)
                    ncols = len(caps[ce_actual])
                cap = None
            if ncols == 2:
                if ample and not m:                   # paràgraf a tota amplada: s'acaba la taula
                    dins = False
                    continue
                col = 0 if x0 < mig - 20 else 1
            else:
                col = 0
                if not m:
                    # una sola columna: només és continuació si és el primer text d'una pàgina nova i el
                    # criteri anterior havia quedat a mitja frase; altrament, s'acaba la taula
                    seguent = col in ultim and pag_ultim is not None and np == pag_ultim + 1
                    if not (seguent and not FI_FRASE.search(ultim[col][2])):
                        dins = False
                        continue
            if m:
                if int(m.group(1)) != ce_actual:
                    avisos.append(f"CE{ce_actual}: criteri numerat {m.group(1)}.{m.group(2)} dins de la seva taula")
                item = [int(m.group(1)), int(m.group(2)), pla[m.end():], 1, col]
                crits.append(item)
                ultim[col] = item
            elif col in ultim:
                ultim[col][2] += " " + pla             # la cel·la continua a la pàgina següent
                ultim[col][3] += 1
            else:
                avisos.append(f"CE{ce_actual}: text sense número a l'inici de la taula: «{pla[:60]}»")
            pag_ultim = np
    return ces, caps, crits, compacta(" ".join(tot)), avisos


def claus_de_columnes(caps, ces_pdf, claus_fitxer):
    """Torna ([(clau, cicle) per columna], capçalera llegida, error). Sense capçalera: la clau única del fitxer."""
    diferents = {tuple(c) for c in caps.values()}
    if not diferents:
        if len(claus_fitxer) != 1:
            return None, [], f"taula sense capçalera i el fitxer té criteris sota {sorted(claus_fitxer)}: no es pot assignar"
        clau = next(iter(claus_fitxer))
        if clau not in CICLE:
            return None, [], f"clau de nivell no prevista al fitxer: {clau}"
        return [(clau, CICLE[clau])], [], None
    cap = list(caps[min(caps)])
    if len({tuple(cursos(x) for x in c) for c in caps.values()}) > 1 or set(caps) != set(ces_pdf):
        return None, sorted(map(list, diferents)), "la capçalera de la taula no és la mateixa a totes les competències"
    if len(cap) > 2:
        return None, cap, f"taula de {len(cap)} columnes: l'eina no l'entén"
    cols = []
    for cella in cap:
        if cursos(cella) not in NIVELLS:
            return None, cap, f"capçalera no prevista: «{cella}»"
        cols.append(NIVELLS[cursos(cella)])
    return cols, cap, None


def aplica(nom, pdf_dir, escriu, forca=False):
    fitxer = ARREL / "eso" / nom / f"{nom}_eso.json"
    dades = json.loads(fitxer.read_text(encoding="utf-8"))
    codi = dades["meta"]["codi_area"].lower()
    ces, caps, crits, tot, avisos = extreu(Path(pdf_dir) / MATERIES[nom])
    informe = {"materia": nom, "pdf": MATERIES[nom], "avisos": avisos, "escrit": False}
    comps = dades["competencies_especifiques"]

    if any(not isinstance(x, dict) for c in comps for v in c["criteris_avaluacio"].values() for x in v):
        informe["no_aplicat"] = "els criteris del fitxer no són objectes {codi, text}"
        return informe
    abans, origen = {}, {}
    for c in comps:
        for k, v in c["criteris_avaluacio"].items():
            abans[k] = abans.get(k, 0) + len(v)
            if v and v[0].get("clau_origen"):
                origen[k] = v[0]["clau_origen"]
    claus_fitxer = {k for k, n in abans.items() if n}
    cols, cap, error = claus_de_columnes(caps, ces, claus_fitxer)
    informe.update(capcalera=cap or "(sense capçalera)", criteris_abans=abans)
    if error:
        informe["no_aplicat"] = error
        return informe
    claus = [k for k, _ in cols]
    informe["columnes"] = claus
    if cap and claus_fitxer != set(claus):
        informe["avisos"].append(f"claus de nivell corregides segons la capçalera del PDF: {sorted(claus_fitxer)} -> {claus}")
    for k, cicle in cols:                               # «ESO13», «ESO4», «ESO12», «ESO34»
        origen.setdefault(k, "ESO" + (cicle[1:] if cicle != "gen" else "GEN"))

    nums = {int(re.sub(r"\D", "", c["codi"])) for c in comps}
    ce_iguals = sum(1 for c in comps if compacta(ces.get(int(re.sub(r"\D", "", c["codi"])), "")) == compacta(c["text"]))
    informe.update(ce_corpus=len(comps), ce_pdf=len(ces), ce_identiques=ce_iguals)
    fora = [x for x in crits if x[0] not in nums]
    if fora:
        informe["avisos"].append(f"{len(fora)} criteris del PDF són de competències que el corpus no té "
                                 f"({sorted({'CE%d' % x[0] for x in fora})}): queden fora")
    ve_del_pdf = set(ces) == nums and ce_iguals > 0
    if not ve_del_pdf:
        informe["avisos"].append("les competències del corpus no són les del PDF (nombre diferent o cap text coincident)")

    units, sense_punt = [], []
    for c in comps:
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
        for i, (clau, cicle) in enumerate(cols):
            items = [x for x in crits if x[0] == n and x[4] == i]
            if [x[1] for x in items] != list(range(1, len(items) + 1)):
                informe["avisos"].append(f"CE{n} {clau}: numeració no correlativa {[x[1] for x in items]}")
            nous[clau] = [{"id": f"eso.{codi}.{cicle}.ca{n}.{m}", "codi": f"CA{n}.{m}", "text": t,
                           "clau_origen": origen[clau]} for _, m, t, _k, _c in items]
            units += [f"eso.{codi}.{cicle}.ca{n}.{m}" for _, m, _t, k, _c in items if k > 1]
            sense_punt += [f"eso.{codi}.{cicle}.ca{n}.{m}" for _, m, t, _k, _c in items if not FI_FRASE.search(t)]
        c["criteris_avaluacio"] = {k: v for k, v in nous.items() if v or k in c["criteris_avaluacio"]}

    despres = {k: sum(len(c["criteris_avaluacio"].get(k, [])) for c in comps) for k in claus}

    # Sabers: no es toquen. S'hi posa l'identificador i es comprova que la frase sencera surt al PDF.
    blocs, ordre, no_trobats, contradiccions = {}, {}, [], 0
    for s in dades.get("sabers_items", []):
        norm = s.get("nivell_norm")
        cicle = CICLE.get(norm, "gen")
        if norm in NIVELL_DE and s.get("nivell") in CICLE_DE_NIVELL and s["nivell"] != NIVELL_DE[norm]:
            cicle = CICLE_DE_NIVELL[s["nivell"]]       # «nivell» i «nivell_norm» es contradiuen: mana «nivell»
            contradiccions += 1
        clau_bloc = (cicle, s.get("bloc"))
        if clau_bloc not in blocs:
            blocs[clau_bloc] = sum(1 for b in blocs if b[0] == cicle) + 1
        ordre[clau_bloc] = ordre.get(clau_bloc, 0) + 1
        s["id"] = f"eso.{codi}.{cicle}.s.b{blocs[clau_bloc]:02d}.{ordre[clau_bloc]:02d}"
        if compacta(s["text"]) not in tot:
            no_trobats.append(s["id"])
    if contradiccions:
        informe["avisos"].append(f"{contradiccions} sabers amb «nivell» i «nivell_norm» contradictoris: "
                                 "l'identificador segueix «nivell» (no s'ha tocat cap dels dos camps)")
    ids = [s["id"] for s in dades.get("sabers_items", [])]
    if len(ids) != len(set(ids)):
        informe["avisos"].append("identificadors de saber repetits")
    crit_no = [x["id"] for c in comps for v in c["criteris_avaluacio"].values()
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
    if cap or not ve_del_pdf:                           # camps nous: només on aporten alguna cosa
        dades["_validacio"].update(pdf=MATERIES[nom], capcalera_columnes=cap,
                                   competencies_identiques_al_pdf=f"{ce_iguals} de {len(comps)} (el PDF en té {len(ces)})")
    if fora:
        dades["_validacio"]["criteris_del_pdf_sense_competencia_al_corpus"] = len(fora)
    dades["meta"]["metode_extraccio"] = ("criteris: PyMuPDF per columnes (curriculum/tools/criteris_eso_pdf.py); "
                                         "resta: pdfplumber (mecanic) + regex (deterministic) — 0 IA generativa")
    if not ve_del_pdf:
        dades["meta"]["metode_extraccio"] = ("criteris: PyMuPDF per columnes (curriculum/tools/criteris_eso_pdf.py), del PDF oficial; "
                                             "competències i sabers: NO extrets del PDF oficial, pendents de refer")
    informe.update(criteris_despres=despres, criteris_no_trobats=crit_no, criteris_units_entre_pagines=units,
                   criteris_sense_punt_final=sense_punt, sabers=len(ids), sabers_no_trobats=no_trobats)
    if escriu and not ve_del_pdf and not forca:
        informe["no_aplicat"] = "les competències del corpus no són les del PDF: cal --forca per escriure-hi els criteris"
    elif escriu:
        fitxer.write_text(json.dumps(dades, ensure_ascii=False, indent=2), encoding="utf-8")
        informe["escrit"] = True
    informe["_dades"] = dades
    return informe


if __name__ == "__main__":
    opcions = {"--escriu", "--forca"}
    args = [a for a in sys.argv[1:] if a not in opcions]
    if not args:
        sys.exit(__doc__)
    for materia in (args[1:] or list(MATERIES)):
        resultat = aplica(materia, args[0], "--escriu" in sys.argv, "--forca" in sys.argv)
        resultat.pop("_dades", None)
        print(json.dumps(resultat, ensure_ascii=False, indent=1))
