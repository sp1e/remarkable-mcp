"""Emulatorns unit-länkar: Windows-utcheckningen gör dem till textfiler, och systemd hoppar då över dem."""
import pytest

from remarkable_mcp.emulator import ANKARE, MARKE, laga_boot

BOOT = f"#!/bin/bash\nset -e\n{ANKARE}\nfor u in a b; do\n  ln -sf /dev/null /run/systemd/system/$u\ndone\n"


def test_lagningen_hamnar_direkt_efter_kopieringen():
    rader = laga_boot(BOOT).splitlines()
    i = rader.index(ANKARE)
    assert MARKE in rader[i + 1]
    assert "*.wants/*" in rader[i + 2] and "ln -s" in rader[i + 2]


def test_riktiga_lankar_lamnas_i_fred():
    assert '[ ! -L "$f" ]' in laga_boot(BOOT)


def test_lagningen_laggs_bara_in_en_gang():
    en = laga_boot(BOOT)
    assert laga_boot(en) == en


def test_okand_boot_ger_fel():
    with pytest.raises(ValueError, match="Hittar inte"):
        laga_boot("#!/bin/bash\necho annan\n")


def test_crlf_ger_fel_i_stallet_for_trasig_boot():
    with pytest.raises(ValueError, match="CRLF"):
        laga_boot(BOOT.replace("\n", "\r\n"))
