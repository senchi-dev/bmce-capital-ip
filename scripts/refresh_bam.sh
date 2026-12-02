#!/bin/bash
# Lance par launchd (~/Library/LaunchAgents/com.marwane.bmceip.bamsync.plist), 3 fois par jour.
# bkam.ma bloque les serveurs de GitHub Actions : les donnees BAM du desk (courbe, adjudications, MONIA)
# sont donc recuperees depuis ce Mac, puis seul le cache est pousse ; ce push declenche le build et le
# deploiement CI. Lit aussi les communiques PDF de la DTFE (finances.gov.ma, pas d'API).
# Ne committe que les fichiers de donnees, jamais le reste de l'arbre de travail.
set -u
cd /Users/mwn/world-data || exit 1
LOG="$HOME/Library/Logs/bmceip-bamsync.log"
FILES="data/desk_cache.json data/courbe_bam_latest.json data/dtfe_cache.json data/bam_series.json"
echo "===== $(date '+%F %T')" >> "$LOG"
# Au reveil du Mac, le reseau n'est pas toujours la : on reessaie pendant 10 minutes avant d'abandonner.
ok=""
for k in $(seq 1 20); do
  git pull --rebase --autostash -q >> "$LOG" 2>&1 && { ok=1; break; }
  sleep 30
done
[ -n "$ok" ] || { echo "git pull KO" >> "$LOG"; exit 1; }
/usr/bin/python3 -c "import sys,warnings; warnings.filterwarnings('ignore'); sys.path.insert(0,'.'); import dtfe; dtfe.sync_dtfe()" >> "$LOG" 2>&1 \
  || echo "sync DTFE KO (finances.gov.ma injoignable ?)" >> "$LOG"
/usr/bin/python3 -c "import sys,warnings; warnings.filterwarnings('ignore'); sys.path.insert(0,'.'); import desk; sys.exit(0 if desk.sync_bam() else 2)" >> "$LOG" 2>&1 \
  || { echo "sync BAM KO (bkam injoignable ?)" >> "$LOG"; exit 1; }
/usr/bin/python3 -W ignore bam_series.py >> "$LOG" 2>&1 || echo "series BAM KO" >> "$LOG"
# Alerte sur le Mac si une source est en retard.
if ! LATE=$(/usr/bin/python3 -W ignore freshness.py 2>&1); then
  echo "$LATE" >> "$LOG"
  MSG=$(echo "$LATE" | sed -n 's/^EN RETARD : \([^(]*\).*/\1/p' | tr '\n' ',' | tr -d '"' | cut -c1-180)
  /usr/bin/osascript -e "display notification \"$MSG\" with title \"BMCE IP : donnees en retard\"" >> "$LOG" 2>&1
fi
git add data/bam_series.json
if git diff --quiet HEAD -- $FILES; then echo "rien de neuf" >> "$LOG"; exit 0; fi
git commit -q -m "data: BAM desk refresh $(date '+%F %H:%M')" -- $FILES >> "$LOG" 2>&1 || { echo "commit KO" >> "$LOG"; exit 1; }
for k in 1 2 3; do
  git push -q >> "$LOG" 2>&1 && { echo "push OK" >> "$LOG"; exit 0; }
  git pull --rebase --autostash -q >> "$LOG" 2>&1
done
echo "push KO" >> "$LOG"; exit 1
