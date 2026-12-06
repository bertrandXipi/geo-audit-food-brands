#!/usr/bin/env python3
"""Saisie manuelle assistée pour les IA sans API utilisable (ChatGPT web, Google AI Mode,
AI Overviews) : prépare un fichier par requête et par répétition, à remplir à la main.

  python3 scripts/saisie.py panels/<slug>.json google_ai_mode --reps 3

Pour chaque fichier manuel/<slug>/<moteur>/<id>-r<n>.md :
  1. ouvrir l'IA dans une fenêtre privée (non connectée), coller la requête telle quelle ;
  2. coller la réponse complète sous la ligne `---` (liens compris) ;
  3. enregistrer une capture pleine page à côté (<id>-r<n>.png) et renseigner `capture:` ;
  4. une nouvelle conversation par répétition.
Puis : python3 scripts/mesurer.py panels/<slug>.json --moteurs google_ai_mode
"""
import argparse
import datetime as dt
import json
import os

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ap = argparse.ArgumentParser()
ap.add_argument("panel")
ap.add_argument("moteur", choices=["chatgpt_web", "google_ai_mode", "google_aio"])
ap.add_argument("--reps", type=int, default=3)
a = ap.parse_args()
panel = json.load(open(a.panel))
d = os.path.join(RACINE, "manuel", panel["slug"], a.moteur)
os.makedirs(d, exist_ok=True)
n = 0
for q in panel["requetes"]:
    for r in range(1, a.reps + 1):
        f = os.path.join(d, f"{q['id']}-r{r}.md")
        if os.path.exists(f):
            continue
        open(f, "w").write(
            f"requete: {q['texte']}\ndate: {dt.date.today().isoformat()} (à corriger : date et heure de la saisie)\n"
            f"modele: (modèle affiché par l'interface, sinon « non affiché »)\ncompte: non connecté\n"
            f"capture: {q['id']}-r{r}.png\n---\n")
        n += 1
print(f"{n} fichiers créés dans {os.path.relpath(d, RACINE)}")
