"""Backupen före ändringar på plattan. Fångar att spärrade dokument följer med och att en avkortad backup godkänns."""
import io
import tarfile

import pytest

from remarkable_mcp.backup import BackupMisslyckades, fillista, kontrollera, tarkommando

SPARRAT = "11111111-2222-3333-4444-555555555555"
FRITT = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def tar_av(filer: dict[str, bytes]) -> bytes:
    ut = io.BytesIO()
    with tarfile.open(fileobj=ut, mode="w") as arkiv:
        for namn, data in filer.items():
            post = tarfile.TarInfo(namn)
            post.size = len(data)
            arkiv.addfile(post, io.BytesIO(data))
    return ut.getvalue()


def test_sparrade_dokument_filtreras_bort_pa_plattan():
    kommando = fillista({SPARRAT})
    assert f"-e {SPARRAT}" in kommando
    assert "grep -v -F" in kommando


def test_utan_sparrar_filtreras_inget():
    assert "grep" not in fillista(set())


def test_ogiltigt_id_hamnar_aldrig_i_kommandot():
    with pytest.raises(ValueError):
        fillista({"x; rm -rf /"})


def test_hemligheter_foljer_inte_med():
    """xochitl.conf har enhetens nycklar och .ssh har inloggningen. Backupen tar bara det som gör plattan till din."""
    kommando = tarkommando(set())
    assert ".config" not in kommando and ".ssh" not in kommando


def test_hel_backup_godkanns(tmp_path):
    fil = tmp_path / "platta.tar"
    fil.write_bytes(tar_av({"xovi/start": b"#!/bin/sh", f"xochitl/{FRITT}.metadata": b"{}"}))
    kvitto = kontrollera(fil, vantat_antal=2, sparrade=set())
    assert kvitto.antal == 2 and len(kvitto.sha256) == 64


def test_avkortad_backup_underkanns(tmp_path):
    fil = tmp_path / "platta.tar"
    fil.write_bytes(tar_av({"xovi/start": b"#!/bin/sh"}))
    with pytest.raises(BackupMisslyckades):
        kontrollera(fil, vantat_antal=2, sparrade=set())


def test_sparrat_dokument_i_backupen_underkanns(tmp_path):
    fil = tmp_path / "platta.tar"
    fil.write_bytes(tar_av({f"xochitl/{SPARRAT}.metadata": b"{}"}))
    with pytest.raises(BackupMisslyckades):
        kontrollera(fil, vantat_antal=1, sparrade={SPARRAT})
