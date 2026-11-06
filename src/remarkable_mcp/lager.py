"""Lokal lagring av text som Claude har läst ur handskrivna sidor."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path


class Textlager:
    """En JSON-fil: {dokument_id: {sida_id: {"text": ..., "version": ...}}}."""

    def __init__(self, fil: Path):
        self._fil = Path(fil)

    def alla(self) -> dict[str, dict[str, dict]]:
        if not self._fil.exists():
            return {}
        return json.loads(self._fil.read_text(encoding="utf-8"))

    def spara(self, dokument_id: str, sida_id: str, text: str, version: str) -> None:
        data = self.alla()
        data.setdefault(dokument_id, {})[sida_id] = {"text": text, "version": version}
        self._fil.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self._fil.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as ut:
            json.dump(data, ut, ensure_ascii=False, indent=1)
        os.replace(tmp, self._fil)
