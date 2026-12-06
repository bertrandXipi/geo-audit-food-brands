#!/usr/bin/env python3
"""Génère l'audit de 2 pages (HTML, Markdown, PDF) à partir des fichiers archivés.

  python3 scripts/rapport.py panels/<slug>.json [--lancement resultats/<slug>/<horo>] [--signaux signaux/<slug>/<horo>]

Par défaut : dernier lancement et derniers signaux. Aucun réseau. Tout le texte vient de
templates/regles.json et templates/audit.html ; tous les chiffres d'analyse.json et signaux.json.
Écrit audits/<slug>/audit.html, audit.md, audit.pdf, preuves.csv.
"""
import argparse
import csv
import glob
import html
import json
import os
import re
import string

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
E = html.escape


def dernier(motif):
    d = sorted(glob.glob(motif))
    return d[-1] if d else None


def jj(date):
    a, m, j = date[:10].split("-")
    return f"{j}/{m}/{a}"


def nom_court(n):
    return re.split(r"[,(]", n)[0].strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("panel")
    ap.add_argument("--lancement")
    ap.add_argument("--signaux")
    a = ap.parse_args()
    panel = json.load(open(a.panel))
    slug = panel["slug"]
    lanc = a.lancement or dernier(os.path.join(RACINE, "resultats", slug, "*/analyse.json")).rsplit("/", 1)[0]
    an = json.load(open(os.path.join(lanc, "analyse.json")))
    meta = json.load(open(os.path.join(lanc, "meta.json")))
    sig_dir = a.signaux or (dernier(os.path.join(RACINE, "signaux", slug, "*/signaux.json")) or "/x").rsplit("/", 1)[0]
    sig = json.load(open(os.path.join(sig_dir, "signaux.json"))) if os.path.exists(os.path.join(sig_dir, "signaux.json")) else None
    comp = os.path.join(lanc, "comparaison.json")
    comp = json.load(open(comp)) if os.path.exists(comp) else None
    regles = json.load(open(os.path.join(RACINE, "templates", "regles.json")))
    rel = lambda p: os.path.relpath(p, RACINE)  # noqa: E731
    preuves = []  # (affirmation, ids, fichiers)

    def preuve(lib, ids):
        preuves.append((lib, ids))
        return len(preuves)

    # --- scores par IA
    scores, notes = [], []
    for m, s in an["moteurs"].items():
        lib = next(r["libelle_moteur"] for r in map(json.loads, open(os.path.join(lanc, "reponses.jsonl"))) if r["moteur"] == m)
        modele = sorted({r["modele"] for r in map(json.loads, open(os.path.join(lanc, "reponses.jsonl")))
                         if r["moteur"] == m and r["modele"]})
        n = preuve(f"{lib} : citée spontanément {s['citee_spontanement']}/{s['reponses_spontanees']}", s["ids_citee"])
        pos = f" · rang moyen {s['position_moyenne']}" if s["position_moyenne"] else ""
        scores.append(f'<div class="score"><div class="ia">{E(lib)} — {E(", ".join(modele))}</div>'
                      f'<div class="val">{s["taux_citation_spontanee_pct"]} %</div>'
                      f'<div class="det">citée dans {s["citee_spontanement"]} réponses sur {s["reponses_spontanees"]} '
                      f'aux questions qui ne la nomment pas{pos} · site cité en source {s["site_cite_en_source"]}/{s["reponses_valides"]} '
                      f'[{n}]</div></div>')
    non_mesures = [x for x in ("ChatGPT", "Google AI Mode / AI Overviews", "Perplexity")
                   if not any(x.split()[0].lower() in k for k in an["moteurs"])]
    if non_mesures:
        scores.append('<div class="score"><div class="ia">' + E(", ".join(non_mesures)) + '</div><div class="val">—</div>'
                      '<div class="det">non mesuré à cette date (voir Méthode). Protocole de saisie prêt.</div></div>')
    note_scores = ("Taux de citation spontanée : part des réponses qui nomment la marque (ou citent son site) parmi les "
                   "réponses à des questions qui ne la nomment pas. Rang : position de la marque parmi les enseignes et "
                   "sites nommés dans la réponse, dans l'ordre d'apparition.")
    if comp:
        t = "; ".join(f"{k} {v['A']} % puis {v['B']} %" for k, v in comp["taux_par_moteur"].items())
        note_scores += (f" Stabilité : même panel relancé ({jj(comp['A'][:10])} {comp['A'][11:13]}h{comp['A'][13:15]} et "
                        f"{comp['B'][11:13]}h{comp['B'][13:15]}) : {t} ; {comp['requetes_au_meme_taux']} requêtes au même taux.")

    # --- occupants
    ent = [e for e in an["entites_frequentes"] if e["nom"] != "[MARQUE]"][:6]
    dom = [d for d in an["domaines_frequents"] if not any(d["domaine"].endswith(x) for x in panel.get("domaines", []))][:6]
    lignes = []
    for e_, d_ in zip(ent + [None] * 8, dom + [None] * 8):
        if not e_ and not d_:
            break
        ce = f'{E(e_["nom"])}</td><td class="n">{e_["reponses"]} ({e_["taux_pct"]} %) [{preuve(e_["nom"], e_["ids"])}]' if e_ else "</td><td>"
        cd = f'{E(d_["domaine"])}</td><td class="n">{d_["reponses"]} ({d_["taux_pct"]} %) [{preuve(d_["domaine"], d_["ids"])}]' if d_ else "</td><td>"
        lignes.append(f"<tr><td>{ce}</td><td>{cd}</td></tr>")
    occupants = (f'<p class="note">Sur les {an["reponses_spontanees"]} réponses aux questions qui ne nomment pas la marque '
                 f'(extraction automatique des noms en gras et des liens).</p>'
                 '<table><tr><th>Enseignes et noms cités</th><th class="n">réponses</th><th>Sites cités en source</th>'
                 '<th class="n">réponses</th></tr>' + "".join(lignes) + "</table>")

    # --- tableau des requêtes
    lib_type = {"marque": "marque", "categorie": "catégorie", "comparaison": "comparaison"}
    rows = []
    for p in an["par_requete"]:
        n = preuve(f"{p['requete_id']} ({p['moteur']})", p["ids"])
        cit = (f'<span class="{"oui" if p["citee"] else "non"}">{p["citee"]}/{p["repetitions"]}</span>'
               if not p["marque_dans_question"] else f'<span class="t">nommée</span>')
        rows.append(f'<tr><td>{p["requete_id"]}</td><td style="width:52%">{E(p["requete"])}</td>'
                    f'<td class="n">{cit}</td><td class="n">{p["site_cite"]}/{p["repetitions"]}</td>'
                    f'<td class="cut" style="width:30%">{E(", ".join(nom_court(x) for x in p["premiers_cites"][:2]))}</td><td class="n">[{n}]</td></tr>')
    multi = len(an["moteurs"]) > 1
    tableau = ('<p class="note">M = question qui nomme la marque, C = catégorie, K = comparaison. Questions complètes : '
               'audit.md et reponses.jsonl.</p><table><tr><th></th><th>Question posée (texte exact)</th><th class="n">marque citée</th>'
               '<th class="n">site en source</th><th>Les plus cités dans les réponses</th><th class="n">preuve</th></tr>'
               + "".join(rows) + "</table>")
    if multi:
        tableau = tableau.replace("<th></th>", "<th>id · IA</th>")

    # --- écarts
    m0 = next(iter(an["moteurs"].values()))
    tot = {k: sum(s[k] for s in an["moteurs"].values()) for k in
           ("reponses_spontanees", "citee_spontanement", "site_cite_en_source", "reponses_valides",
            "questions_de_marque", "questions_de_marque_site_cite")}
    sans_info = sum(len(s["questions_de_marque_sans_info"]) for s in an["moteurs"].values())
    ids_sans_info = [i for s in an["moteurs"].values() for i in s["questions_de_marque_sans_info"]]
    citation, citation_id = "", ""
    textes = {r["id"]: r["texte"] for r in map(json.loads, open(os.path.join(lanc, "reponses.jsonl")))}
    for i in ids_sans_info:
        phr = [x.strip() for x in re.split(r"(?<=[.!?])\s+", textes[i].replace("\n", " "))
               if re.search(r"(pas trouvé|rien trouvé|n'ai trouvé aucun|aucune information)", x) and len(x) < 260]
        if phr:
            citation, citation_id = re.sub(r"[*_`#]", "", phr[0]).strip(), i
            break
    premiers = ", ".join(nom_court(e["nom"]) for e in ent[:4]) or "—"
    domaines = ", ".join(d["domaine"] for d in dom[:4]) or "—"
    marque_sig = sig["marques"][0] if sig else None
    conc_sig = sig["marques"][1:] if sig else []
    v = {"spont": tot["reponses_spontanees"], "cite": tot["citee_spontanement"],
         "taux": round(100 * tot["citee_spontanement"] / tot["reponses_spontanees"]) if tot["reponses_spontanees"] else 0,
         "premiers": premiers, "domaines": domaines, "site_cite": tot["site_cite_en_source"], "valides": tot["reponses_valides"],
         "site_cite_marque": tot["questions_de_marque_site_cite"], "q_marque": tot["questions_de_marque"], "sans_info": sans_info,
         "citation": citation, "citation_id": citation_id}
    cond = {"absente_categorie": bool(panel.get("site")) and v["taux"] < 30,
            "site_jamais_source": bool(panel.get("site")) and v["site_cite"] < 0.2 * v["valides"],
            "ia_peu_informee": bool(panel.get("site")) and v["q_marque"] > 0 and sans_info >= max(2, v["q_marque"] // 4) and bool(citation),
            "pas_de_site": not panel.get("site")}
    ids_ecart = {"absente_categorie": [i for s in an["moteurs"].values() for i in s["ids_citee"]] or
                 [l["id"] for l in an["reponses"] if not l["marque_dans_question"]][:6],
                 "site_jamais_source": [i for s in an["moteurs"].values() for i in s["ids_site_cite"]],
                 "ia_peu_informee": ids_sans_info, "pas_de_site": [l["id"] for l in an["reponses"]][:6]}
    if marque_sig:
        mc = [c["mentions_tiers"] for c in conc_sig]
        v.update({"mentions": marque_sig["mentions_tiers"], "edito": len(marque_sig["mentions_editoriales"]),
                  "mentions_conc": str(round(sum(mc) / len(mc), 1)).replace(".", ",") if mc else "—",
                  "noms_conc": ", ".join(c["nom"] for c in conc_sig) or "—",
                  "videos": len(marque_sig["youtube"]["videos_nommant_la_marque"]),
                  "videos_conc": sum(len(c["youtube"]["videos_nommant_la_marque"]) for c in conc_sig)})
        # Écart retenu seulement s'il est net : moins de 60 % de la moyenne des concurrents, eux-mêmes à 3 ou plus.
        cond["peu_de_mentions"] = bool(mc) and sum(mc) / len(mc) >= 3 and marque_sig["mentions_tiers"] < 0.6 * sum(mc) / len(mc)
        cond["pas_youtube"] = v["videos"] == 0
        sm = marque_sig.get("site_mesures")
        if sm:
            manque = [x for x, ok in (("LocalBusiness / Store", sm["local_business"]), ("Organization", sm["organization"]),
                                      ("sameAs (réseaux, fiche Google)", bool(sm["schema_sameAs"])),
                                      ("adresse", "address" in sm["schema_champs"]),
                                      ("horaires", any("opening" in c for c in sm["schema_champs"]))) if not ok]
            v.update({"types": ", ".join(sm["schema_types"]) or "aucun", "manque": ", ".join(manque)})
            cond["pas_localbusiness"] = not sm["local_business"] or not sm["schema_sameAs"]
            bots = [k for k, x in sm["robots_ia"].items() if x == "bloqué"]
            v["bots"] = ", ".join(bots)
            cond["robots_bloques"] = bool(bots)
        ids_ecart.update({"peu_de_mentions": [r["brut"] for r in marque_sig["recherches"]],
                          "pas_youtube": [r["brut"] for r in marque_sig["recherches"] if "youtube" in r["brut"]],
                          "pas_localbusiness": [rel(os.path.join(sig_dir, "brut"))], "robots_bloques": [rel(os.path.join(sig_dir, "brut"))]})
    retenus = [r for r in regles["ecarts"] if cond.get(r["cle"])][:5]
    ecarts, plan = [], []
    for r in retenus:
        n = preuve(r["titre"], ids_ecart.get(r["cle"], []))
        sup = "supposé" in r["statut"]
        ecarts.append(f'<div class="ecart"><span class="pastille {"suppose" if sup else "mesure"}"></span><b>{E(r["titre"])}</b>. '
                      f'{E(r["constat"].format(**v))} <span class="statut">— {E(r["statut"])} [{n}]</span></div>')
        plan.append(f'<li><b>{r["delai"]}</b> · {E(r["action"])}</li>')

    # --- signaux comparés
    if sig:
        th = "".join(f"<th>{E(nom_court(x['nom']))}</th>" for x in sig["marques"])
        def ligne(lib, f):
            return f"<tr><td>{lib}</td>" + "".join(f"<td>{f(x)}</td>" for x in sig["marques"]) + "</tr>"
        sm = lambda x: x.get("site_mesures") or {}  # noqa: E731
        signaux = ("<table><tr><th></th>" + th + "</tr>"
                   + ligne("Sites tiers qui la nomment (dont hors annuaires)", lambda x: f"{x['mentions_tiers']} ({len(x['mentions_editoriales'])})")
                   + ligne("Vidéos YouTube qui la nomment (titres)", lambda x: len(x["youtube"]["videos_nommant_la_marque"]))
                   + ligne("schema.org LocalBusiness / Store", lambda x: ("oui" if sm(x).get("local_business") else "non") if sm(x) else "—")
                   + ligne("schema.org sameAs", lambda x: len(sm(x).get("schema_sameAs", [])) if sm(x) else "—")
                   + ligne("Robots d'IA bloqués", lambda x: (", ".join(k for k, y in sm(x)["robots_ia"].items() if y == "bloqué") or "aucun") if sm(x) else "—")
                   + ligne("llms.txt", lambda x: ("oui" if sm(x).get("llms_txt") else "non") if sm(x) else "—")
                   + "</table>"
                   + f'<p class="note">Relevé du {jj(sig["date"])} : 3 recherches web fixes + 5 libres sous consigne fixe et 2 recherches YouTube par marque, pages comptées seulement si leur titre ou adresse nomme la marque '
                     f'(résultats bruts archivés dans {E(rel(sig_dir))}/brut/), 1 page d\'accueil, robots.txt et llms.txt. '
                     "Fiche Google et transcriptions YouTube non mesurées (pas d'API utilisée).</p>")
    else:
        signaux = '<p class="note">Signaux non relevés pour ce lancement.</p>'

    moteurs_txt = ", ".join(f"{s} via CLI officiel" for s in an["moteurs"])
    methode = (f"{meta['nb_requetes']} questions écrites comme un acheteur les poserait (marque, catégorie, comparaison), "
               f"posées {meta['repetitions']} fois chacune dans une conversation neuve, le {jj(meta['debut'])} "
               f"({moteurs_txt} ; consigne : « {meta['consigne_systeme']} »). Chaque réponse brute est archivée avec "
               f"sa date, le modèle et le texte exact de la question ({rel(lanc)}/brut/). Détection de la marque : nom ou "
               f"variantes ({', '.join(panel.get('alias', []))}) ou lien vers {', '.join(panel.get('domaines', [])) or '—'}. "
               "Les questions qui nomment la marque ne comptent pas dans le taux spontané. ChatGPT et Google AI Mode "
               "n'ont pas d'accès programmatique ouvert ici : protocole de saisie manuelle prêt (scripts/saisie.py).")
    preuves_txt = (f"Renvois [1] à [{len(preuves)}] : audits/{slug}/preuves.csv donne, pour chacun, les identifiants de réponses "
                   f"(ex. C01-claude-r2 = question C01, répétition 2) et le fichier brut archivé correspondant.")
    sous_titre = panel.get("sous_titre", panel.get("nature", ""))
    intro = panel.get("intro") or (f"Quand un acheteur pose une question à une IA, celle-ci cite-t-elle {E(panel['marque'])} ? "
                                   "Mesure sur des questions réelles, répétées, chaque réponse archivée ; puis les écarts "
                                   "qui l'expliquent et ce qu'on peut faire en 30 jours.")
    tpl = string.Template(open(os.path.join(RACINE, "templates", "audit.html")).read())
    page = tpl.substitute(classe="long" if meta["nb_requetes"] > 23 else "", marque=E(panel["marque"]), sous_titre=E(sous_titre), date=jj(meta["debut"]), intro=intro,
                          nb_cols=len(scores), scores="".join(scores), note_scores=E(note_scores), occupants=occupants,
                          nb_requetes=meta["nb_requetes"], reps=meta["repetitions"], tableau=tableau,
                          ecarts="".join(ecarts), plan="".join(plan), signaux=signaux, methode=E(methode),
                          rappel=E(regles["rappel"]), preuves=E(preuves_txt))
    out = os.path.join(RACINE, "audits", slug)
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, "audit.html"), "w").write(page)

    # Markdown : même contenu, lisible dans le dépôt.
    md = [f"# Visibilité dans les IA : {panel['marque']}", "", f"Audit GEO · mesure du {jj(meta['debut'])} · lancement `{rel(lanc)}`", ""]
    md += ["## Score par IA", ""] + [f"- **{m}** : citée spontanément {s['citee_spontanement']}/{s['reponses_spontanees']} "
                                    f"({s['taux_citation_spontanee_pct']} %), rang moyen {s['position_moyenne']}, site cité en source "
                                    f"{s['site_cite_en_source']}/{s['reponses_valides']}" for m, s in an["moteurs"].items()]
    md += ["", "## Questions", "", "| id | question | type | citée | site en source | plus cités |", "|---|---|---|---|---|---|"]
    md += [f"| {p['requete_id']} | {p['requete']} | {p['type']} | {'nommée' if p['marque_dans_question'] else str(p['citee']) + '/' + str(p['repetitions'])} "
           f"| {p['site_cite']}/{p['repetitions']} | {', '.join(nom_court(x) for x in p['premiers_cites'][:3])} |" for p in an["par_requete"]]
    md += ["", "## 5 écarts", ""] + [f"{i}. **{r['titre']}** — {r['constat'].format(**v)} _({r['statut']})_" for i, r in enumerate(retenus, 1)]
    md += ["", "## Plan 30 jours", ""] + [f"- {r['delai']} · {r['action']}" for r in retenus]
    md += ["", "## Méthode", "", methode, "", regles["rappel"], ""]
    open(os.path.join(out, "audit.md"), "w").write("\n".join(md))

    with open(os.path.join(out, "preuves.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["renvoi", "affirmation", "reponse_ou_fichier", "fichier_brut"])
        brut = {r["id"]: r["brut"] for r in map(json.loads, open(os.path.join(lanc, "reponses.jsonl")))}
        for i, (lib, ids) in enumerate(preuves, 1):
            for x in ids or [""]:
                w.writerow([i, lib, x, brut.get(x, x)])

    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        pg = b.new_page()
        pg.goto("file://" + os.path.join(out, "audit.html"))
        pg.pdf(path=os.path.join(out, "audit.pdf"), format="A4", print_background=True, prefer_css_page_size=True)
        b.close()
    print(rel(out), "écarts :", [r["cle"] for r in retenus])


if __name__ == "__main__":
    main()
