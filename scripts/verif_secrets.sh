#!/usr/bin/env bash
# Cherche des secrets dans les fichiers suivis par git et dans ceux prêts à l'être (DoD d).
# Ne lit aucun .env : ils sont exclus par .gitignore et signalés s'ils étaient suivis.
cd "$(dirname "$0")/.." || exit 2
motifs='sk-[A-Za-z0-9_-]{20,}|sk-ant-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{30,}|pplx-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{30,}|xox[bp]-[A-Za-z0-9-]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|(api[_-]?key|secret|token|password)["'"'"' ]*[:=] *["'"'"'][A-Za-z0-9_/+=-]{16,}'
fichiers=$( { git ls-files; git ls-files --others --exclude-standard; } | sort -u)
suivis_env=$(echo "$fichiers" | grep -E '(^|/)\.env|credentials|\.pem$|\.key$' || true)
trouves=$(echo "$fichiers" | tr '\n' '\0' | xargs -0 grep -IlE "$motifs" 2>/dev/null || true)
if [ -n "$suivis_env" ] || [ -n "$trouves" ]; then
  echo "SECRETS POSSIBLES :"; echo "$suivis_env"; echo "$trouves"; exit 1
fi
echo "aucun secret trouvé dans $(echo "$fichiers" | wc -l | tr -d ' ') fichiers"
