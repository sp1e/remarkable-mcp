"""Pennlåset från datorns sida. Fångar ett lås som begärs av misstag och beröring som blir pennhändelser."""
from remarkable_mcp.demon import HUVUD, TYP_BEROERING, TYP_BOK, TYP_PENNA, lyssnakommando, pennblock


def _ram(typ, data):
    return HUVUD.pack(typ, len(data)) + data


def test_laset_begars_bara_nar_nagon_bett_om_det():
    assert "--grab" not in lyssnakommando(vaken=True, grab=False)
    assert lyssnakommando(vaken=True, grab=True).endswith("lyssna --vaken --grab")


def test_bara_pennans_ramar_nar_ritplattan():
    block = [_ram(TYP_BOK, b"bok") + _ram(TYP_PENNA, b"abc"), _ram(TYP_BEROERING, b"x") + _ram(TYP_PENNA, b"def")]
    assert list(pennblock(block)) == [b"abc", b"def"]


def test_ram_delad_mellan_tva_block_blir_hel():
    hel = _ram(TYP_PENNA, b"abcdef")
    assert list(pennblock([hel[:4], hel[4:]])) == [b"abcdef"]
