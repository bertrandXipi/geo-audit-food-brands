#!/usr/bin/env python3
"""Diagnostic des signaux d'une marque et de ses concurrents (panel["comparer"]).

  python3 scripts/signaux.py panels/<slug>.json

Pour chaque marque :
  - mentions web hors de son site : domaines tiers dont un résultat NOMME la marque (titre ou adresse),
    pris dans les résultats bruts de 3 recherches web fixes + 5 recherches libres sous une consigne fixe
    (outil de recherche de Claude) et dans les
    résultats consultés par l'IA pendant les lancements de mesure (on compte des pages, pas ce que dit le modèle) ;
  - YouTube : mêmes résultats bruts sur `site:youtube.com "<marque>"` (titres/descriptions
    indexés ; les transcriptions ne sont PAS mesurées : il faudrait l'API YouTube) ;
  - site : 1 page d'accueil + robots.txt + llms.txt, données structurées schema.org,
    robots d'IA autorisés ou bloqués.
Sortie : signaux/<slug>/<horodatage>/signaux.json + brut/.
"""
import datetime as dt
import glob
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(__file__))
from analyser import STOP, correspond, domaine, norm  # noqa: E402
from moteurs import DOSSIER_NEUTRE  # noqa: E402

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"
ROBOTS_IA = ["GPTBot", "OAI-SearchBot", "ChatGPT-User", "Google-Extended", "ClaudeBot", "Claude-SearchBot",
             "PerplexityBot", "CCBot"]
# Annuaires et agrégateurs : comptés à part des mentions « éditoriales » (presse, blogs, guides).
ANNUAIRES = ["pagesjaunes.fr", "societe.com", "pappers.fr", "annuaire-entreprises.data.gouv.fr", "infogreffe.fr",
             "verif.com", "facebook.com", "instagram.com", "linkedin.com", "tripadvisor.fr", "tripadvisor.com",
             "google.com", "villepratique.fr", "mappy.com", "justacote.com", "cylex.fr", "hoodspot.fr",
             "kompass.com", "manageo.fr", "corporama.com", "lefigaro.fr/societes", "wanderlog.com", "yelp.fr",
             "petitfute.com", "restaurantguru.com", "horaires.lefigaro.fr", "118712.fr", "pagesjaunes.com"]


def recherche(q, brut, explorer=False):
    """Recherche web via le CLI Claude ; renvoie les URL et titres des résultats bruts.
    explorer=True : le modèle enchaîne 5 recherches variées autour de q (même consigne pour chaque marque)."""
    os.makedirs(DOSSIER_NEUTRE, exist_ok=True)
    consigne = (f"Fais exactement une recherche web avec la requête suivante, sans la modifier : {q}\n"
                "Puis réponds seulement « fait ».")
    if explorer:
        consigne = (f"Trouve des pages web, hors du site de l'entreprise elle-même, qui mentionnent : {q}. "
                    "Fais exactement 5 recherches web différentes (presse locale, blogs et guides gourmands, "
                    "offices de tourisme, annuaires, réseaux et avis), puis réponds seulement « fait ».")
    with open(brut, "w") as out:
        subprocess.run(["claude", "-p", consigne, "--model", "sonnet" if explorer else "haiku", "--tools", "WebSearch",
                        "--allowedTools", "WebSearch", "--setting-sources", "", "--strict-mcp-config",
                        "--disable-slash-commands", "--no-session-persistence",
                        "--output-format", "stream-json", "--verbose"],
                       cwd=DOSSIER_NEUTRE, stdout=out, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                       timeout=240)
    urls, titres, requetes = [], [], []
    for l in open(brut):
        try:
            e = json.loads(l)
        except ValueError:
            continue
        if e.get("type") == "assistant":
            for c in e["message"].get("content", []):
                if c.get("type") == "tool_use":
                    requetes.append(c["input"].get("query"))
        if e.get("type") == "user":
            for c in e["message"].get("content", []):
                if isinstance(c, dict) and c.get("type") == "tool_result":
                    s = str(c.get("content"))
                    for t, u in re.findall(r'"title":"((?:[^"\\]|\\.)*)","url":"([^"]+)"', s):
                        urls.append(u)
                        titres.append(t)
    return {"requete": q, "requetes_lancees": requetes, "urls": urls, "titres": titres,
            "brut": os.path.relpath(brut, RACINE)}


def nomme(nom, texte):
    """Vrai si tous les mots distinctifs du nom (plus de 3 lettres, hors articles) sont dans le texte."""
    mots = [w for w in norm(nom).replace("'", " ").split() if len(w) > 3 and w not in STOP]
    t = norm(texte).replace("-", " ")
    return bool(mots) and all(w in t for w in mots)


# Jetons publics embarqués dans les pages de tiers (clé Maps, jeton vitrine Shopify…) : masqués à l'archivage.
SECRETS = re.compile(r"AIza[0-9A-Za-z_-]{30,}|sk-[A-Za-z0-9_-]{20,}|pplx-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{30,}|"
                     r"AKIA[0-9A-Z]{16}|((?:api[_-]?key|secret|token|password)[\"' ]*[:=] *[\"'])[A-Za-z0-9_/+=-]{16,}", re.I)


def masquer(txt):
    return SECRETS.sub(lambda m: (m.group(1) or "") + "[masqué]", txt)


def get(url, brut):
    """Une requête GET via curl (certificats système) ; renvoie (code HTTP, corps). L'archive est masquée."""
    p = subprocess.run(["curl", "-sL", "--max-time", "30", "-A", UA, "-o", brut, "-w", "%{http_code}", url],
                       capture_output=True, text=True)
    corps = open(brut, errors="replace").read() if os.path.exists(brut) else ""
    open(brut, "w").write(masquer(corps))
    return int(p.stdout or 0), corps


def vu_pendant_la_mesure(slug, nom, doms, exclues):
    """Pages tierces qui nomment la marque parmi les résultats de recherche consultés par l'IA
    pendant les lancements de mesure (fichiers bruts déjà archivés : aucun réseau).
    Les questions qui nomment la marque auditée sont exclues pour ne pas l'avantager."""
    trouves = {}
    for f in sorted(glob.glob(os.path.join(RACINE, "resultats", slug, "*", "brut", "*.jsonl"))):
        if os.path.basename(f).split("-")[0] in exclues:
            continue
        for l in open(f, errors="replace"):
            if '"tool_result"' not in l:
                continue
            for t, u in re.findall(r'"title":"((?:[^"\\]|\\.)*)","url":"([^"]+)"', l.replace('\\"', '"')):
                d = domaine(u)
                if nomme(nom, t + " " + u) and not correspond(d, doms):
                    trouves.setdefault(d, {"url": u, "titre": t, "fichier": os.path.relpath(f, RACINE)})
    return trouves


def types_jsonld(html):
    types, sameas, champs = [], [], set()
    for bloc in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S):
        try:
            d = json.loads(bloc.strip())
        except ValueError:
            continue
        pile = d if isinstance(d, list) else [d]
        while pile:
            x = pile.pop()
            if isinstance(x, list):
                pile += x
                continue
            if not isinstance(x, dict):
                continue
            t = x.get("@type")
            if t:
                types += t if isinstance(t, list) else [t]
            if x.get("sameAs"):
                sameas += x["sameAs"] if isinstance(x["sameAs"], list) else [x["sameAs"]]
            champs |= {k for k in ("address", "telephone", "openingHours", "openingHoursSpecification", "geo",
                                   "aggregateRating", "review", "priceRange", "logo") if x.get(k)}
            pile += [v for v in x.values() if isinstance(v, (dict, list))]
    return sorted(set(types)), sorted(set(sameas)), sorted(champs)


def robots_ia(txt):
    """Pour chaque robot d'IA : bloqué si un groupe le visant (ou *) contient `Disallow: /`."""
    groupes, cour, regles = [], [], []
    for l in txt.splitlines():
        l = l.split("#")[0].strip()
        if not l or ":" not in l:
            continue
        k, v = [s.strip() for s in l.split(":", 1)]
        if k.lower() == "user-agent":
            if regles:
                groupes.append((cour, regles))
                cour, regles = [], []
            cour.append(v.lower())
        elif k.lower() in ("disallow", "allow"):
            regles.append((k.lower(), v))
    if cour:
        groupes.append((cour, regles))
    res = {}
    for bot in ROBOTS_IA:
        g = [r for ua, r in groupes if bot.lower() in ua] or [r for ua, r in groupes if "*" in ua]
        bloque = any(k == "disallow" and v == "/" for r in g for k, v in r)
        res[bot] = "bloqué" if bloque else ("règle propre" if any(bot.lower() in ua for ua, _ in groupes) else "autorisé")
    return res


def une_marque(m, dossier):
    slug = re.sub(r"[^a-z0-9]+", "-", m["nom"].lower()).strip("-")
    b = os.path.join(dossier, "brut", slug)
    os.makedirs(b, exist_ok=True)
    doms = m.get("domaines", [])
    nom = m["nom"]
    out = {"nom": nom, "site": m.get("site"), "domaines": doms, "recherches": []}
    tiers = {}
    ville = m.get("ville", "")
    for i, q in enumerate([f'"{nom}" {ville}'.strip(), f'{nom} {ville} avis', f'{nom} {ville} presse article blog',
                           f'{nom} ({ville})']):
        r = recherche(q, os.path.join(b, f"web{i + 1}.jsonl"), explorer=i == 3)
        out["recherches"].append(r)
    videos = {}
    for i, q in enumerate([f'site:youtube.com "{nom}"', f'"{nom}" vidéo youtube']):
        yt = recherche(q, os.path.join(b, f"youtube{i + 1}.jsonl"))
        out["recherches"].append(yt)
        for t, u in zip(yt["titres"], yt["urls"]):
            if "youtube.com" in u or "youtu.be" in u:
                videos[u] = {"titre": t, "url": u, "nomme_la_marque": nomme(nom, t)}
    out["youtube"] = {"videos": list(videos.values()),
                      "videos_nommant_la_marque": [v for v in videos.values() if v["nomme_la_marque"]],
                      "transcriptions": "non mesurées (API YouTube nécessaire)"}
    for r in out["recherches"]:
        for t, u in zip(r["titres"], r["urls"]):
            d = domaine(u)
            # Le moteur ignore souvent les guillemets : on ne garde que les résultats qui nomment la marque.
            if nomme(nom, t + " " + u) and not correspond(d, doms) and "youtube.com" not in d:
                tiers.setdefault(d, u)
    out["mentions_recherches"] = len(tiers)
    vus = vu_pendant_la_mesure(m["slug_panel"], nom, doms, m["questions_de_marque"])
    out["vus_pendant_la_mesure"] = vus
    for d, x in vus.items():
        if "youtube.com" not in d:
            tiers.setdefault(d, x["url"])
    out["domaines_tiers"] = sorted(tiers)
    out["mentions_tiers"] = len(tiers)
    out["mentions_annuaires"] = sorted(d for d in tiers if any(correspond(d, [a.split("/")[0]]) for a in ANNUAIRES))
    out["mentions_editoriales"] = sorted(d for d in tiers if d not in out["mentions_annuaires"])
    if m.get("site"):
        site = m["site"].rstrip("/")
        code, html = get(site, os.path.join(b, "accueil.html"))
        types, sameas, champs = types_jsonld(html)
        _, robots = get(site + "/robots.txt", os.path.join(b, "robots.txt"))
        code_llms, llms = get(site + "/llms.txt", os.path.join(b, "llms.txt"))
        out["site_mesures"] = {
            "code_accueil": code, "schema_types": types, "schema_sameAs": sameas, "schema_champs": champs,
            "local_business": any(t in types for t in ("LocalBusiness", "Store", "FoodEstablishment", "GroceryStore")),
            "organization": "Organization" in types or "OnlineStore" in types,
            "robots_ia": robots_ia(robots),
            "llms_txt": code_llms == 200 and len(llms) > 20 and "<html" not in llms[:500].lower(),
        }
    return out


def main(chemin):
    panel = json.load(open(chemin))
    horo = dt.datetime.now().strftime("%Y-%m-%dT%H%M%S")
    dossier = os.path.join(RACINE, "signaux", panel["slug"], horo)
    os.makedirs(os.path.join(dossier, "brut"))
    cibles = [{"nom": panel["marque"], "site": panel.get("site"), "domaines": panel.get("domaines", []),
               "ville": panel.get("ville", "")}] + panel.get("comparer", [])
    res = {"date": dt.datetime.now().astimezone().isoformat(timespec="seconds"), "slug": panel["slug"],
           "marques": []}
    for c in cibles:
        c["slug_panel"] = panel["slug"]
        c["questions_de_marque"] = {q["id"] for q in panel["requetes"]
                                    if any(norm(a) in norm(q["texte"]) for a in [panel["marque"]] + panel.get("alias", []))}
        print("…", c["nom"], flush=True)
        res["marques"].append(une_marque(c, dossier))
    json.dump(res, open(os.path.join(dossier, "signaux.json"), "w"), ensure_ascii=False, indent=1)
    for x in res["marques"]:
        s = x.get("site_mesures", {})
        print(f"{x['nom']}: {x['mentions_tiers']} domaines tiers ({len(x['mentions_editoriales'])} éditoriaux), "
              f"YouTube {len(x['youtube']['videos_nommant_la_marque'])} vidéo(s), schema {s.get('schema_types')}, "
              f"robots IA bloqués {[k for k, v in s.get('robots_ia', {}).items() if v == 'bloqué']}")
    print(os.path.relpath(dossier, RACINE))


if __name__ == "__main__":
    main(sys.argv[1])
