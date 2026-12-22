#!/bin/bash
# Criée : installation et mise à jour des prix (Mac).
#   criee.sh installer      copie l'addon et rafraîchit les prix toutes les 10 minutes (LaunchAgent)
#   criee.sh desinstaller   enlève l'addon, la tâche et les fichiers de Criée
#   criee.sh                télécharge les prix s'ils ont changé
# Ne télécharge que des prix, depuis le site de Criée, et n'écrit que dans les dossiers Criee* des AddOns.
set -euo pipefail
export LC_ALL=C
SITE="${CRIEE_SITE:-https://yomsman33.github.io/criee/addon}"
SLOTS=20
HOME_DIR="${HOME:?}/Library/Application Support/Criee"
AGENT_ID="io.github.yomsman33.criee"
AGENT="${HOME:?}/Library/LaunchAgents/$AGENT_ID.plist"

# Un vrai dossier AddOns de Forever, sinon on ne touche à rien
check_addons() {
  case "${1:-}" in
    */_forever_/Interface/AddOns) ;;
    *) echo "Dossier des AddOns inattendu : « ${1:-} »" >&2; return 1 ;;
  esac
}

find_addons() {
  if [ -n "${CRIEE_ADDONS:-}" ]; then echo "$CRIEE_ADDONS"; return; fi
  local r
  for r in "/Applications/World of Warcraft" "$HOME/Applications/World of Warcraft" /Volumes/*/"World of Warcraft" /Volumes/*/Applications/"World of Warcraft"; do
    if [ -d "$r/_forever_" ]; then echo "$r/_forever_/Interface/AddOns"; return; fi
  done
}

sha() { if command -v shasum >/dev/null; then shasum -a 256 "$1"; else sha256sum "$1"; fi | cut -d' ' -f1; }

fetch() {   # nom empreinte destination
  curl -fsS --compressed --max-time 60 -o "$3" "$SITE/$1?v=${2:0:12}"
  [ "$(sha "$3")" = "$2" ] || { echo "$1 : téléchargement incomplet, on réessaiera." >&2; return 1; }
}

put() { cp "$1" "$2.tmp" && mv -f "$2.tmp" "$2"; }   # le jeu ne peut pas lire un fichier à moitié écrit

update() {  # dossier des AddOns
  local v data static old_data="" old_static="" i d
  check_addons "$1"
  v="$(curl -fsS --max-time 30 "$SITE/version.txt?t=$(date +%s)")"
  read -r data static _ <<<"$v"
  [[ "$data" =~ ^[0-9a-f]{64}$ && "$static" =~ ^[0-9a-f]{64}$ ]] || { echo "Réponse inattendue du site." >&2; return 1; }
  if [ -f "$HOME_DIR/version.txt" ]; then read -r old_data old_static _ <"$HOME_DIR/version.txt" || true; fi
  if [ "$data" = "$old_data" ] && [ "$static" = "$old_static" ]; then return 0; fi
  if [ "$static" != "$old_static" ]; then
    fetch static.lua "$static" "$HOME_DIR/static.tele" || return 1
    put "$HOME_DIR/static.tele" "$1/Criee/Static.lua"
  fi
  if [ "$data" != "$old_data" ]; then
    fetch data.lua "$data" "$HOME_DIR/data.tele" || return 1
    put "$HOME_DIR/data.tele" "$1/Criee/Data.lua"
    for i in $(seq 1 $SLOTS); do
      d="$1/Criee_MAJ$(printf %02d "$i")"
      if [ -d "$d" ]; then put "$HOME_DIR/data.tele" "$d/Data.lua"; fi
    done
  fi
  echo "$data $static" >"$HOME_DIR/version.txt"
}

remove_addon() {
  local i
  check_addons "$1"
  rm -rf "${1:?}/Criee"
  for i in $(seq 1 $SLOTS); do rm -rf "${1:?}/Criee_MAJ$(printf %02d "$i")"; done
}

case "${1:-}" in
installer)
  src="$(cd "$(dirname "$0")/.." && pwd)"
  addons="$(find_addons)"
  while [ -z "$addons" ]; do
    echo "Je ne trouve pas WoW Forever. Glisse ici le dossier « _forever_ » puis appuie sur Entrée :"
    read -r p; p="${p%"${p##*[! ]}"}"; p="${p%/}"; p="${p%\'}"; p="${p#\'}"; p="${p//\\ / }"
    [ -n "$p" ] || exit 1
    if [ -d "$p" ] && [ "$(basename "$p")" = "_forever_" ]; then addons="$p/Interface/AddOns"; fi
  done
  check_addons "$addons"
  mkdir -p "$addons" "$HOME_DIR" "$HOME/Library/LaunchAgents"
  remove_addon "$addons"
  cp -R "$src/Criee" "$addons/Criee"
  for i in $(seq 1 $SLOTS); do
    n="$(printf %02d "$i")"; d="$addons/Criee_MAJ$n"
    mkdir -p "$d"
    sed "s/{N}/$n/" "$src/outils/emplacement.toc" >"$d/Criee_MAJ$n.toc"
    cp "$addons/Criee/Data.lua" "$d/Data.lua"
  done
  echo "  Addon copié dans $addons"
  cp "$src/outils/criee.sh" "$HOME_DIR/criee.sh"
  printf '%s' "$addons" >"$HOME_DIR/addons.txt"
  printf '' >"$HOME_DIR/version.txt"
  if update "$addons"; then echo "  Derniers prix téléchargés"; else echo "  Prix du zip utilisés pour l'instant"; fi
  cat >"$AGENT" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$AGENT_ID</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$HOME_DIR/criee.sh</string></array>
  <key>StartInterval</key><integer>600</integer>
  <key>RunAtLoad</key><true/>
  <key>ProcessType</key><string>Background</string>
</dict></plist>
PLIST
  launchctl unload "$AGENT" 2>/dev/null || true
  launchctl load "$AGENT"
  echo "  Mise à jour automatique toutes les 10 minutes activée"
  echo "C'est installé. Relance complètement le jeu, puis tape /criee."
  ;;
desinstaller)
  launchctl unload "$AGENT" 2>/dev/null || true
  rm -f "$AGENT"
  if [ -f "$HOME_DIR/addons.txt" ]; then remove_addon "$(cat "$HOME_DIR/addons.txt")"; fi
  for f in criee.sh addons.txt version.txt data.tele static.tele; do rm -f "${HOME_DIR:?}/$f"; done
  rmdir "$HOME_DIR" 2>/dev/null || true
  echo "Criée est désinstallé."
  ;;
*)
  addons="$(cat "$HOME_DIR/addons.txt")"
  [ -d "$addons/Criee" ] || exit 0
  update "$addons"
  ;;
esac
