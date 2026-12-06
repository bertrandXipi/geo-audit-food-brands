#!/usr/bin/env python3
"""Interroge les IA sur un panel de requêtes et archive chaque réponse brute.

  python3 scripts/mesurer.py panels/<slug>.json --moteurs claude --reps 3
  python3 scripts/mesurer.py panels/<slug>.json --moteurs chatgpt_web   # ingère manuel/<slug>/chatgpt_web/

Sortie : resultats/<slug>/<horodatage>/ avec meta.json, reponses.jsonl, brut/.
Deux lancements = deux dossiers datés, même format, comparables (scripts/comparer.py).
"""
import argparse
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import moteurs as M  # noqa: E402

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANUELS = {"chatgpt_web", "google_ai_mode", "google_aio"}


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def lire_manuel(path):
    """Fichier préparé par saisie.py : en-tête `clé: valeur`, ligne `---`, puis la réponse collée."""
    entete, _, texte = open(path).read().partition("\n---\n")
    meta = dict(l.split(":", 1) for l in entete.splitlines() if ":" in l)
    meta = {k.strip(): v.strip() for k, v in meta.items()}
    texte = texte.strip()
    return meta, texte


def une_mesure(job, dossier):
    q, moteur, n = job["q"], job["moteur"], job["rep"]
    rid = f"{q['id']}-{moteur}-r{n}"
    t0 = time.time()
    if moteur in MANUELS:
        src = job["fichier"]
        meta, texte = lire_manuel(src)
        brut = os.path.join(dossier, "brut", rid + ".md")
        shutil.copy(src, brut)
        r = {"texte": texte, "modele": meta.get("modele") or None, "urls_consultees": [],
             "erreur": None if texte else "réponse non collée", "cout_usd": None,
             "date_saisie": meta.get("date"), "capture": meta.get("capture") or None}
    else:
        brut = os.path.join(dossier, "brut", rid + (".json" if moteur.endswith("_api") else ".jsonl"))
        for essai in range(2):
            try:
                r = M.MOTEURS[moteur](q["texte"], brut)
            except Exception as e:  # noqa: BLE001 — on archive l'échec tel quel
                r = {"texte": "", "modele": None, "urls_consultees": [], "erreur": repr(e)[:500], "cout_usd": None}
            if not r["erreur"] and r["texte"]:
                break
    return {
        "id": rid, "requete_id": q["id"], "type": q["type"], "requete": q["texte"],
        "moteur": moteur, "libelle_moteur": M.LIBELLES.get(moteur, moteur), "repetition": n,
        "date": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "duree_s": round(time.time() - t0, 1), "brut": os.path.relpath(brut, RACINE), "brut_sha256": sha(brut),
        **r,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("panel")
    ap.add_argument("--moteurs", default="claude")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--parallele", type=int, default=4)
    ap.add_argument("--requetes", help="ids séparés par des virgules (test)")
    a = ap.parse_args()

    panel = json.load(open(a.panel))
    slug = panel["slug"]
    requetes = panel["requetes"]
    if a.requetes:
        requetes = [q for q in requetes if q["id"] in a.requetes.split(",")]
    moteurs = a.moteurs.split(",")
    for m in moteurs:
        if m in M.CLES and not os.environ.get(M.CLES[m]):
            sys.exit(f"{m} : variable {M.CLES[m]} absente de l'environnement")
        if m not in M.MOTEURS and m not in MANUELS:
            sys.exit(f"moteur inconnu : {m}")

    horo = dt.datetime.now().strftime("%Y-%m-%dT%H%M%S")
    dossier = os.path.join(RACINE, "resultats", slug, horo)
    os.makedirs(os.path.join(dossier, "brut"))

    jobs = []
    for m in moteurs:
        for q in requetes:
            for n in range(1, a.reps + 1):
                job = {"q": q, "moteur": m, "rep": n}
                if m in MANUELS:
                    f = os.path.join(RACINE, "manuel", slug, m, f"{q['id']}-r{n}.md")
                    if not os.path.exists(f):
                        continue
                    job["fichier"] = f
                jobs.append(job)

    versions = {}
    for outil, cmd in (("claude", ["claude", "--version"]), ("codex", ["codex", "--version"])):
        if outil in moteurs:
            versions[outil] = subprocess.run(cmd, capture_output=True, text=True).stdout.strip()
    meta = {"slug": slug, "marque": panel["marque"], "horodatage": horo,
            "debut": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "panel": os.path.relpath(os.path.abspath(a.panel), RACINE), "panel_sha256": sha(a.panel),
            "moteurs": moteurs, "repetitions": a.reps, "nb_requetes": len(requetes),
            "nb_mesures_prevues": len(jobs), "versions_cli": versions, "consigne_systeme": M.SYSTEME}
    json.dump(meta, open(os.path.join(dossier, "meta.json"), "w"), ensure_ascii=False, indent=1)

    sortie = open(os.path.join(dossier, "reponses.jsonl"), "w")
    faits = erreurs = 0
    cout = 0.0
    with cf.ThreadPoolExecutor(a.parallele) as ex:
        for r in ex.map(lambda j: une_mesure(j, dossier), jobs):
            sortie.write(json.dumps(r, ensure_ascii=False) + "\n")
            sortie.flush()
            faits += 1
            erreurs += bool(r["erreur"])
            cout += r.get("cout_usd") or 0
            print(f"[{faits}/{len(jobs)}] {r['id']} {'ERREUR ' + r['erreur'][:80] if r['erreur'] else 'ok'} {r['duree_s']}s",
                  flush=True)
    meta.update({"fin": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                 "nb_mesures": faits, "nb_erreurs": erreurs, "cout_usd_total": round(cout, 3)})
    json.dump(meta, open(os.path.join(dossier, "meta.json"), "w"), ensure_ascii=False, indent=1)
    print(os.path.relpath(dossier, RACINE))


if __name__ == "__main__":
    main()
