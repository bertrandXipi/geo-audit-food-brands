#!/usr/bin/env python3
"""Compare deux lancements du même panel (analyse.json déjà calculé dans chacun).

  python3 scripts/comparer.py resultats/<slug>/<A> resultats/<slug>/<B>

Vérifie qu'ils sont comparables (même panel, mêmes requêtes, même nombre de répétitions)
puis affiche l'écart de taux par moteur et par requête. Écrit comparaison.json dans B.
"""
import json
import os
import sys


def charge(d):
    return json.load(open(os.path.join(d, "meta.json"))), json.load(open(os.path.join(d, "analyse.json")))


def questions(d):
    """Textes exacts posés, relus dans les réponses archivées (indépendant des autres champs du panel)."""
    return sorted({(r["requete_id"], r["requete"]) for r in map(json.loads, open(os.path.join(d, "reponses.jsonl")))})


def main(a, b):
    (ma, xa), (mb, xb) = charge(a), charge(b)
    controles = {
        "memes_questions_mot_pour_mot": questions(a) == questions(b),
        "memes_moteurs": ma["moteurs"] == mb["moteurs"],
        "memes_repetitions": ma["repetitions"] == mb["repetitions"],
        "memes_ids_de_reponses": sorted(r["id"] for r in xa["reponses"]) == sorted(r["id"] for r in xb["reponses"]),
        "dates_differentes": ma["horodatage"] != mb["horodatage"],
    }
    moteurs = {}
    for m in xa["moteurs"]:
        if m in xb["moteurs"]:
            ta, tb = xa["moteurs"][m]["taux_citation_spontanee_pct"], xb["moteurs"][m]["taux_citation_spontanee_pct"]
            moteurs[m] = {"A": ta, "B": tb}
    ia = {(p["requete_id"], p["moteur"]): p for p in xa["par_requete"]}
    requetes = []
    for p in xb["par_requete"]:
        q = ia.get((p["requete_id"], p["moteur"]))
        if q:
            requetes.append({"requete_id": p["requete_id"], "moteur": p["moteur"], "A": q["taux_pct"], "B": p["taux_pct"],
                             "premiers_A": q["premiers_cites"], "premiers_B": p["premiers_cites"]})
    stables = sum(r["A"] == r["B"] for r in requetes)
    out = {"A": ma["horodatage"], "B": mb["horodatage"], "controles": controles, "comparable": all(controles.values()),
           "taux_par_moteur": moteurs, "requetes_au_meme_taux": f"{stables}/{len(requetes)}", "par_requete": requetes}
    json.dump(out, open(os.path.join(b, "comparaison.json"), "w"), ensure_ascii=False, indent=1)
    print("comparable :", out["comparable"], controles)
    for m, t in moteurs.items():
        print(f"{m}: {t['A']} % -> {t['B']} %")
    print("requêtes au même taux :", out["requetes_au_meme_taux"])
    for r in requetes:
        if r["A"] != r["B"]:
            print(f"  {r['requete_id']} {r['moteur']}: {r['A']} -> {r['B']}")


if __name__ == "__main__":
    main(sys.argv[1].rstrip("/"), sys.argv[2].rstrip("/"))
