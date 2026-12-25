#!/bin/bash
# Disposable Debian/Ubuntu CI host, run as root. No interfaces or rules installed.
set -euo pipefail
umask 077
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
# Synthetic addresses, never contacted. Use the template renderer directly.
python3 - "$work" <<'PY'
from scripts import stage
from pathlib import Path
import base64, json, os, sys
dest = Path(sys.argv[1])
site = json.loads((stage.ROOT / 'configs/site.json.example').read_text())
for name in stage.KEYS.values():
    (dest / name).write_bytes(base64.b64encode(os.urandom(32)))
for role in stage.ROLES:
    for name, data in stage.render(role, site, dest).items():
        file = dest / role / "etc" / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(data)
PY
for role in gateway relay vps; do
    bash scripts/validate.sh "$work/$role" "$role"
done
