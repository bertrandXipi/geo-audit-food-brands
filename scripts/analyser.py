#!/usr/bin/env python3
"""Relève, réponse par réponse, si la marque est citée, à quel rang, quels concurrents
et quelles sources apparaissent ; puis agrège en taux par moteur et par requête.

  python3 scripts/analyser.py resultats/<slug>/<horodatage>

Écrit analyse.json et requetes.csv dans le dossier du lancement. Aucun réseau.
Chaque chiffre agrégé garde la liste des identifiants de réponses dont il est tiré.
"""
import collections
import csv
import json
import os
import re
import sys
import unicodedata
from urllib.parse import urlparse

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Premiers mots d'un passage en gras qui signalent un intertitre, pas un nom d'enseigne.
STOP = set("""ce ces cette mon ma mes notre nos votre vos pour en a au aux les le la l un une des du de
infos info conseil conseils avis ou quand comment pourquoi quel quelle quels quelles prix tarif tarifs
attention astuce resume en bref ce que a savoir important note option options alternative alternatives
si sur avec sans par mais et ou donc car oui non aucun aucune deux trois quatre cinq plus moins tres
bon bien meilleur meilleure meilleurs top liste sources source voici autres autre pistes piste ideal idees idee exemple""".split())


def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.replace("’", "'").replace("-", " ")
    return re.sub(r"\s+", " ", s)


def domaine(url):
    try:
        d = urlparse(url if "//" in url else "http://" + url).netloc.lower()
    except ValueError:
        return ""
    d = d.split(":")[0]
    return d[4:] if d.startswith("www.") else d


def urls_du_texte(t):
    brutes = re.findall(r"https?://[^\s)\]>\"'*]+", t)
    nues = re.findall(r"\[([a-z0-9.-]+\.[a-z]{2,})(?:/[^\]]*)?\]", t, re.I)
    return [u.rstrip(".,;:") for u in brutes] + nues


def correspond(dom, domaines):
    return any(dom == d or dom.endswith("." + d) for d in domaines)


class Marques:
    def __init__(self, panel):
        self.alias = [norm(a) for a in [panel["marque"]] + panel.get("alias", [])]
        self.domaines = panel.get("domaines", [])
        self.ignorer = {norm(x) for x in panel.get("ignorer", [])}
        self.conc = [(c["nom"], [norm(a) for a in [c["nom"]] + c.get("alias", [])], c.get("domaines", []))
                     for c in panel.get("concurrents", [])]

    def cle_nom(self, nom):
        n = norm(nom)
        if any(a in n or (len(n) > 4 and n in a) for a in self.alias):
            return "__MARQUE__"
        for c, alias, _ in self.conc:
            if any(a in n for a in alias):
                return c
        return None

    def cle_domaine(self, dom):
        if correspond(dom, self.domaines):
            return "__MARQUE__"
        for c, _, doms in self.conc:
            if correspond(dom, doms):
                return c
        return None


def entites(texte, m):
    """Noms d'enseignes, marques et sites dans l'ordre d'apparition (extraction automatique)."""
    vus = []
    for x in re.finditer(r"\*\*([^*\n]{2,80})\*\*", texte):
        nom = x.group(1).strip().rstrip(" :")
        mots = norm(nom).split()
        if (not mots or x.group(1).strip().endswith(":") or len(mots) > 7 or mots[0] in STOP
                or not nom[0].isupper() or re.fullmatch(r"[\d\s,.€%h–-]+", nom)):
            continue
        if norm(nom) in m.ignorer or norm(re.split(r"[,(]", nom)[0]).strip() in m.ignorer or re.match(r"\s*[:—–]", texte[x.end():x.end() + 3]) or (
                len(mots) == 1 and re.match(r"\s*\|", texte[x.end():x.end() + 3])):
            continue  # « **Goût** : … » ou « | **Origine** | » : intitulés, pas des enseignes
        cle = m.cle_nom(nom) or norm(re.split(r"[,(–]| - ", nom)[0]).strip()
        vus.append((x.start(), cle, nom))
    for x in re.finditer(r"https?://[^\s)\]>\"'*]+|\[([a-z0-9.-]+\.[a-z]{2,})[^\]]*\]", texte, re.I):
        dom = domaine(x.group(1) or x.group(0))
        if dom:
            vus.append((x.start(), m.cle_domaine(dom) or dom, dom))
    nt = norm(texte)
    for a in m.alias:
        i = nt.find(a)
        if i >= 0:
            vus.append((i, "__MARQUE__", a))
    vus.sort()
    ordre, noms = [], {}
    for _, cle, nom in vus:
        if cle not in ordre:
            ordre.append(cle)
            noms[cle] = nom
    return ordre, noms


def analyser_reponse(r, m):
    t = r.get("texte") or ""
    nt = norm(t)
    doms_texte = [domaine(u) for u in urls_du_texte(t)]
    doms_consultes = [domaine(u) for u in r.get("urls_consultees", []) if u.startswith("http")]
    ordre, noms = entites(t, m)
    citee = "__MARQUE__" in ordre
    return {
        "id": r["id"], "requete_id": r["requete_id"], "type": r["type"], "moteur": r["moteur"],
        "erreur": bool(r.get("erreur")) or not t,
        "marque_dans_question": any(a in norm(r["requete"]) for a in m.alias),
        "marque_citee": citee,
        "position": ordre.index("__MARQUE__") + 1 if citee else None,
        "nb_entites": len(ordre),
        "site_cite_en_source": any(correspond(d, m.domaines) for d in doms_texte),
        "site_consulte": any(correspond(d, m.domaines) for d in doms_consultes),
        "concurrents_connus": sorted({c for c in ordre if c in {x[0] for x in m.conc}}),
        "entites": [noms[c] if c != "__MARQUE__" else "[MARQUE]" for c in ordre],
        "cles": ordre,
        "domaines_cites": sorted(set(doms_texte)),
        "declare_ne_pas_trouver": bool(re.search(r"(je n'ai (pas|rien) trouve|aucune information|je ne (connais|trouve) pas|pas trouve d'information|n'ai trouve aucune)", nt)),
    }


def pct(a, b):
    return round(100 * a / b) if b else None


def ic95(a, b):
    """Intervalle de Wilson à 95 % (en %), adapté aux petits effectifs et aux taux proches de 0.
    Ajouté le 03/11/2026 : deux lancements du même panel donnent 24 % puis 17 % (marque A) ;
    un taux seul fait croire à un écart réel, l'intervalle montre qu'ils se recouvrent."""
    if not b:
        return None
    z, p = 1.96, a / b
    c = (p + z * z / (2 * b)) / (1 + z * z / b)
    m = z * ((p * (1 - p) / b + z * z / (4 * b * b)) ** 0.5) / (1 + z * z / b)
    return [round(100 * max(0, c - m)), round(100 * min(1, c + m))]


def main(dossier):
    meta = json.load(open(os.path.join(dossier, "meta.json")))
    panel = json.load(open(os.path.join(RACINE, meta["panel"])))
    m = Marques(panel)
    reps = [json.loads(l) for l in open(os.path.join(dossier, "reponses.jsonl"))]
    lignes = [analyser_reponse(r, m) for r in reps]
    ok = [l for l in lignes if not l["erreur"]]

    par_moteur = {}
    for mot in sorted({l["moteur"] for l in ok}):
        L = [l for l in ok if l["moteur"] == mot]
        spont = [l for l in L if not l["marque_dans_question"]]
        cit = [l for l in spont if l["marque_citee"]]
        par_type = {}
        for ty in ("marque", "categorie", "comparaison"):
            s = [l for l in spont if l["type"] == ty]
            par_type[ty] = {"reponses": len(s), "citee": sum(l["marque_citee"] for l in s),
                            "taux_pct": pct(sum(l["marque_citee"] for l in s), len(s))}
        induites = [l for l in L if l["marque_dans_question"]]
        par_moteur[mot] = {
            "reponses_valides": len(L),
            "reponses_spontanees": len(spont),
            "citee_spontanement": len(cit),
            "taux_citation_spontanee_pct": pct(len(cit), len(spont)),
            "ic95_pct": ic95(len(cit), len(spont)),
            "ids_citee": [l["id"] for l in cit],
            "position_moyenne": round(sum(l["position"] for l in cit) / len(cit), 1) if cit else None,
            "par_type": par_type,
            "requetes_citee_au_moins_une_fois": sorted({l["requete_id"] for l in cit}),
            "site_cite_en_source": sum(l["site_cite_en_source"] for l in L),
            "ids_site_cite": [l["id"] for l in L if l["site_cite_en_source"]],
            "questions_de_marque": len(induites),
            "questions_de_marque_site_consulte": sum(l["site_consulte"] for l in induites),
            "questions_de_marque_site_cite": sum(l["site_cite_en_source"] for l in induites),
            "questions_de_marque_sans_info": [l["id"] for l in induites if l["declare_ne_pas_trouver"]],
        }

    # Ce qui occupe les réponses à la place de la marque (questions sans la marque).
    ent, dom, ent_ids, dom_ids, libelle = collections.Counter(), collections.Counter(), {}, {}, {}
    for l in ok:
        if l["marque_dans_question"]:
            continue
        for cle, nom in zip(l["cles"], l["entites"]):
            if cle == "__MARQUE__" or "." in cle:
                continue
            ent[cle] += 1
            ent_ids.setdefault(cle, []).append(l["id"])
            libelle.setdefault(cle, cle if cle in {x[0] for x in m.conc} else nom)
        for d in l["domaines_cites"]:
            dom[d] += 1
            dom_ids.setdefault(d, []).append(l["id"])
    nb_spont = sum(1 for l in ok if not l["marque_dans_question"])

    par_requete = []
    for q in panel["requetes"]:
        for mot in par_moteur:
            L = [l for l in ok if l["requete_id"] == q["id"] and l["moteur"] == mot]
            if not L:
                continue
            c = [l for l in L if l["marque_citee"]]
            top = collections.Counter(n for l in L for k, n in zip(l["cles"], l["entites"]) if k != "__MARQUE__")
            par_requete.append({
                "requete_id": q["id"], "type": q["type"], "requete": q["texte"], "moteur": mot,
                "repetitions": len(L), "citee": len(c), "taux_pct": pct(len(c), len(L)),
                "marque_dans_question": L[0]["marque_dans_question"],
                "positions": [l["position"] for l in c],
                "site_cite": sum(l["site_cite_en_source"] for l in L),
                "premiers_cites": [n for n, _ in top.most_common(3)],
                "ids": [l["id"] for l in L],
            })

    out = {
        "lancement": os.path.relpath(dossier, RACINE), "marque": meta["marque"], "date": meta["debut"][:10],
        "moteurs": par_moteur,
        "reponses_total": len(lignes), "reponses_en_erreur": [l["id"] for l in lignes if l["erreur"]],
        "concurrents_connus_cites": {c: sum(c in l["concurrents_connus"] for l in ok if not l["marque_dans_question"])
                                     for c in [x[0] for x in m.conc]},
        "reponses_spontanees": nb_spont,
        "entites_frequentes": [{"nom": libelle[k], "reponses": n, "taux_pct": pct(n, nb_spont), "ic95_pct": ic95(n, nb_spont), "ids": ent_ids[k]}
                               for k, n in ent.most_common(15)],
        "domaines_frequents": [{"domaine": d, "reponses": n, "taux_pct": pct(n, nb_spont), "ids": dom_ids[d]}
                               for d, n in dom.most_common(15)],
        "par_requete": par_requete,
        "reponses": lignes,
    }
    json.dump(out, open(os.path.join(dossier, "analyse.json"), "w"), ensure_ascii=False, indent=1)
    with open(os.path.join(dossier, "requetes.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["requete_id", "type", "moteur", "requete", "repetitions", "citee", "taux_pct",
                    "marque_dans_question", "positions", "site_cite", "premiers_cites", "ids"])
        for p in par_requete:
            w.writerow([p["requete_id"], p["type"], p["moteur"], p["requete"], p["repetitions"], p["citee"],
                        p["taux_pct"], p["marque_dans_question"], " ".join(map(str, p["positions"])),
                        p["site_cite"], " | ".join(p["premiers_cites"]), " ".join(p["ids"])])
    for mot, s in par_moteur.items():
        print(f"{mot}: citée spontanément {s['citee_spontanement']}/{s['reponses_spontanees']} "
              f"({s['taux_citation_spontanee_pct']} %, IC95 {s['ic95_pct']}), position moy. {s['position_moyenne']}, "
              f"site cité en source {s['site_cite_en_source']}/{s['reponses_valides']}")
    print("erreurs :", len(out["reponses_en_erreur"]))


if __name__ == "__main__":
    main(sys.argv[1].rstrip("/"))
