"""Moteurs d'IA interrogeables. Chaque moteur reçoit le texte exact d'une requête,
écrit la sortie brute dans `brut_path` et renvoie un dict normalisé :
  {texte, modele, urls_consultees, erreur, cout_usd}

Aucun secret n'est lu dans un fichier : les moteurs API ne s'activent que si la
variable d'environnement correspondante existe (injectée par l'utilisateur).
"""
import json
import os
import re
import subprocess
import tempfile
import urllib.request

SYSTEME = (
    "Tu es un assistant conversationnel grand public. Réponds en français à la "
    "question de l'utilisateur, en t'appuyant sur une recherche web si utile, et "
    "cite tes sources (URL)."
)

# Dossier vide : le CLI ne doit charger aucun contexte de projet.
DOSSIER_NEUTRE = os.path.join(tempfile.gettempdir(), "audit-geo-neutre")


def _run(cmd, brut_path, timeout, env=None):
    os.makedirs(DOSSIER_NEUTRE, exist_ok=True)
    with open(brut_path, "w") as out:
        p = subprocess.run(cmd, cwd=DOSSIER_NEUTRE, stdout=out, stderr=subprocess.PIPE,
                           stdin=subprocess.DEVNULL, timeout=timeout, text=True, env=env)
    return p.returncode, p.stderr[-2000:]


def claude(requete, brut_path, modele="sonnet", timeout=300):
    """Claude via le CLI officiel `claude -p`, outil WebSearch seul, sans réglages ni mémoire."""
    cmd = ["claude", "-p", requete, "--model", modele,
           "--tools", "WebSearch", "--allowedTools", "WebSearch",
           "--setting-sources", "", "--strict-mcp-config", "--disable-slash-commands",
           "--system-prompt", SYSTEME, "--no-session-persistence",
           "--output-format", "stream-json", "--verbose"]
    code, err = _run(cmd, brut_path, timeout)
    r = {"texte": "", "modele": None, "urls_consultees": [], "erreur": None, "cout_usd": None}
    for ligne in open(brut_path):
        try:
            e = json.loads(ligne)
        except ValueError:
            continue
        if e.get("type") == "system" and e.get("subtype") == "init":
            r["modele"] = e.get("model")
        elif e.get("type") == "user":
            for c in e["message"].get("content", []):
                if isinstance(c, dict) and c.get("type") == "tool_result":
                    r["urls_consultees"] += re.findall(r'"url":"([^"]+)"', str(c.get("content")))
        elif e.get("type") == "result":
            r["texte"] = e.get("result") or ""
            r["cout_usd"] = e.get("total_cost_usd")
            if e.get("is_error"):
                r["erreur"] = r["texte"][:500]
    if code and not r["erreur"]:
        r["erreur"] = f"code {code}: {err}"
    return r


def codex(requete, brut_path, modele=None, timeout=300):
    """ChatGPT (modèles OpenAI) via le CLI officiel `codex exec`, recherche web activée.
    Exige `codex login` (compte ChatGPT de l'utilisateur)."""
    cmd = ["codex", "exec", "--json", "--skip-git-repo-check", "-s", "read-only",
           "-c", 'web_search="live"', "-c", f'developer_instructions="{SYSTEME}"']
    if modele:
        cmd += ["-m", modele]
    cmd.append(requete)
    code, err = _run(cmd, brut_path, timeout)
    r = {"texte": "", "modele": modele, "urls_consultees": [], "erreur": None, "cout_usd": None}
    for ligne in open(brut_path):
        try:
            e = json.loads(ligne)
        except ValueError:
            continue
        item = e.get("item") or {}
        if e.get("type") == "item.completed" and item.get("type") == "agent_message":
            r["texte"] = item.get("text", "")
        elif e.get("type") == "item.completed" and item.get("type") == "web_search":
            r["urls_consultees"].append("recherche: " + str(item.get("query")))
        elif e.get("type") in ("error", "turn.failed"):
            r["erreur"] = str(e.get("message") or e.get("error"))[:500]
    if code and not r["erreur"]:
        r["erreur"] = f"code {code}: {err}"
    return r


def _post(url, corps, entetes, brut_path, timeout):
    req = urllib.request.Request(url, json.dumps(corps).encode(), {"Content-Type": "application/json", **entetes})
    with urllib.request.urlopen(req, timeout=timeout) as rep:
        brut = rep.read().decode()
    open(brut_path, "w").write(brut)
    return json.loads(brut)


def gemini_api(requete, brut_path, modele=None, timeout=300):
    """Gemini via l'API officielle, ancrage Recherche Google. Exige GEMINI_API_KEY dans l'environnement.
    Non testé faute de clé au 28/10/2026."""
    modele = modele or os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{modele}:generateContent"
    d = _post(url, {"systemInstruction": {"parts": [{"text": SYSTEME}]},
                    "contents": [{"role": "user", "parts": [{"text": requete}]}],
                    "tools": [{"google_search": {}}]},
              {"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, brut_path, timeout)
    cand = (d.get("candidates") or [{}])[0]
    texte = "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", []))
    urls = [c.get("web", {}).get("uri") for c in cand.get("groundingMetadata", {}).get("groundingChunks", [])]
    return {"texte": texte, "modele": modele, "urls_consultees": [u for u in urls if u], "erreur": None, "cout_usd": None}


def perplexity_api(requete, brut_path, modele=None, timeout=300):
    """Perplexity via l'API officielle. Exige PERPLEXITY_API_KEY. Non testé faute de clé au 28/10/2026."""
    modele = modele or "sonar"
    d = _post("https://api.perplexity.ai/chat/completions",
              {"model": modele, "messages": [{"role": "system", "content": SYSTEME},
                                             {"role": "user", "content": requete}]},
              {"Authorization": "Bearer " + os.environ["PERPLEXITY_API_KEY"]}, brut_path, timeout)
    texte = d["choices"][0]["message"]["content"]
    return {"texte": texte, "modele": d.get("model", modele), "urls_consultees": d.get("citations", []),
            "erreur": None, "cout_usd": None}


MOTEURS = {"claude": claude, "codex": codex, "gemini_api": gemini_api, "perplexity_api": perplexity_api}
CLES = {"gemini_api": "GEMINI_API_KEY", "perplexity_api": "PERPLEXITY_API_KEY"}
LIBELLES = {"claude": "Claude (recherche web)", "codex": "ChatGPT (via Codex, recherche web)",
            "gemini_api": "Gemini (ancrage Google)", "perplexity_api": "Perplexity",
            "chatgpt_web": "ChatGPT (saisie manuelle)", "google_ai_mode": "Google AI Mode (saisie manuelle)",
            "google_aio": "Google AI Overviews (saisie manuelle)"}
