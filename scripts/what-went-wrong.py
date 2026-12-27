"""What a failed run of the journeys says about the server, short enough for an annotation.

    python scripts/what-went-wrong.py journeys.log
"""

import json
import sys

told: dict[str, int] = {}
for line in open(sys.argv[1], encoding="utf8", errors="replace"):
    _, brace, rest = line.partition('{"time"')
    if not brace:
        continue
    try:
        said = json.loads(brace + rest)
    except ValueError:
        continue
    at = said["time"][11:19]
    if said["message"] == "slow request":
        text = f"{at} {said['method']} {said['route']} took {said['ms']} ms"
    elif said["level"] == "error":
        # The last line of a trace names what happened
        why = (said.get("error") or "").strip().splitlines() or [""]
        text = f"{at} {said['message']} {said.get('step') or said.get('reader') or ''}: {why[-1][:240]}"
    else:
        continue
    told[text] = told.get(text, 0) + 1
print("%0A".join([*told][-40:]) or "The server reported nothing")
