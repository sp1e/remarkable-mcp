"""Lokal lagring av text som Claude har läst ur handskrivna sidor."""
from __future__ import annotations

import json
import os
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

LAS_VANTA_S = 10.0  # Längre än en sparning tar; annars är en annan session hängd och felet ska synas.


@contextmanager
def _last(fil: Path) -> Iterator[None]:
    """Ensamrätt till filen mellan läsning och skrivning, också mellan processer. Låset sitter på en egen fil,
    eftersom själva textfilen byts ut med os.replace."""
    fil.parent.mkdir(parents=True, exist_ok=True)
    with open(fil.with_name(fil.name + ".las"), "a+b") as las:
        _ta(las)
        try:
            yield
        finally:
            _slapp(las)


if os.name == "nt":
    import msvcrt

    def _ta(las) -> None:
        slut = time.monotonic() + LAS_VANTA_S
        while True:
            try:
                las.seek(0)
                msvcrt.locking(las.fileno(), msvcrt.LK_NBLCK, 1)
                return
            except OSError:
                if time.monotonic() > slut:
                    raise TimeoutError(f"Textlagret {las.name} är låst av en annan session sedan {LAS_VANTA_S:.0f} s.")
                time.sleep(0.02)

    def _slapp(las) -> None:
        las.seek(0)
        msvcrt.locking(las.fileno(), msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _ta(las) -> None:
        fcntl.flock(las.fileno(), fcntl.LOCK_EX)

    def _slapp(las) -> None:
        fcntl.flock(las.fileno(), fcntl.LOCK_UN)


def _byt_ut(tmp: str, fil: Path) -> None:
    """Windows nekar os.replace medan någon annan har filen öppen, till exempel virusskyddet eller en läsare
    utanför MCP-servern. Försök igen en stund innan felet får synas."""
    slut = time.monotonic() + LAS_VANTA_S
    while True:
        try:
            os.replace(tmp, fil)
            return
        except PermissionError:
            if time.monotonic() > slut:
                os.unlink(tmp)
                raise
            time.sleep(0.05)


class Textlager:
    """En JSON-fil: {dokument_id: {sida_id: {"text": ..., "version": ...}}}."""

    def __init__(self, fil: Path):
        self._fil = Path(fil)

    def alla(self) -> dict[str, dict[str, dict]]:
        with _last(self._fil):
            return self._las()

    def _las(self) -> dict[str, dict[str, dict]]:
        if not self._fil.exists():
            return {}
        return json.loads(self._fil.read_text(encoding="utf-8"))

    def spara(self, dokument_id: str, sida_id: str, text: str, version: str) -> None:
        with _last(self._fil):
            data = self._las()
            data.setdefault(dokument_id, {})[sida_id] = {"text": text, "version": version}
            fd, tmp = tempfile.mkstemp(dir=self._fil.parent, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as ut:
                json.dump(data, ut, ensure_ascii=False, indent=1)
            _byt_ut(tmp, self._fil)
