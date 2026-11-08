"""SSH-lagret. Fångar skrivande kommandon, injektion via id och trasiga tar-svar."""
import io
import json
import socket
import subprocess
import tarfile

import pytest

from remarkable_mcp.platta import OgiltigtId, Platta, PlattanSvararInte, ssh_argv, svarar, valj_vard

DOK = "3d4e2bd7-4998-4556-8876-b95c0d4abb2c"
SIDA = "9b1ad61b-9f81-4788-a918-a03b8b4bcd5c"


ANNAN = "11111111-1111-4111-8111-111111111111"


def logg(*rader: str) -> bytes:
    """Rader som journalctl visar dem: färgkoder runt meddelandet och källkodsplatsen sist."""
    return "".join(f"00:10:17.1 \x1b[01;32m{r}\x1b[0;37m (run /home/runner/work/x.cpp:1)\n" for r in rader).encode()


def oppnad(id_: str) -> str:
    return f"rm.documentlockmanager   Opening document in unlocked mode: {id_}"


def stangd(id_: str) -> str:
    return f"rm.docworker              -> worker on {id_} now exiting"


def test_oppet_dokument_ur_appens_logg():
    assert Platta(Fake(logg(oppnad(DOK)))).oppet_dokument() == DOK


def test_oppet_dokument_ar_det_senast_oppnade():
    assert Platta(Fake(logg(oppnad(ANNAN), stangd(ANNAN), oppnad(DOK)))).oppet_dokument() == DOK


def test_inget_dokument_ar_oppet_efter_stangning():
    assert Platta(Fake(logg(oppnad(DOK), stangd(DOK)))).oppet_dokument() is None


def test_en_annan_boks_arbetare_stanger_inte_det_oppna_dokumentet():
    assert Platta(Fake(logg(oppnad(DOK), stangd(ANNAN)))).oppet_dokument() == DOK


def test_lasskarmen_doljer_det_oppna_dokumentet():
    assert Platta(Fake(logg(oppnad(DOK), "rm.passcodehandler       lock changed: true"))).oppet_dokument() is None


def test_dokumentet_ar_oppet_igen_efter_upplasning():
    fake = Fake(logg(oppnad(DOK), "rm.passcodehandler       lock changed: true",
                     "rm.passcodehandler       lock changed: false"))
    assert Platta(fake).oppet_dokument() == DOK


def test_tom_logg_ger_inget_oppet_dokument():
    assert Platta(Fake(b"")).oppet_dokument() is None


def test_loggen_laser_bara_appens_process_i_denna_uppstart():
    fake = Fake(b"")
    Platta(fake).oppet_dokument()
    assert fake.kommandon == [fake.kommandon[0]]
    assert "journalctl -b _PID=$p" in fake.kommandon[0] and "pidof xochitl) &&" in fake.kommandon[0]


def tar_av(filer: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        for namn, data in filer.items():
            info = tarfile.TarInfo(namn)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class Fake:
    def __init__(self, svar=b""):
        self.svar = svar
        self.kommandon = []

    def __call__(self, kommando):
        self.kommandon.append(kommando)
        return self.svar


def test_ssh_argv_krav_nyckel_och_aldrig_interaktivt():
    argv = ssh_argv("10.11.99.1", "C:/nyckel", "ls")
    assert argv[0] == "ssh"
    assert ["-i", "C:/nyckel"] == argv[argv.index("-i"):argv.index("-i") + 2]
    assert "BatchMode=yes" in argv and "IdentitiesOnly=yes" in argv
    assert argv[-2:] == ["root@10.11.99.1", "ls"]


def test_metadata_tolkas_ur_tar():
    fake = Fake(tar_av({f"{DOK}.metadata": json.dumps({"visibleName": "Å"}).encode()}))
    assert Platta(fake).metadata() == {DOK: {"visibleName": "Å"}}


def test_tar_med_annat_filnamn_ignoreras():
    fake = Fake(tar_av({"../../ond.metadata": b"{}", f"{DOK}.metadata": b"{}"}))
    assert list(Platta(fake).metadata()) == [DOK]


def test_trasig_json_i_en_fil_stoppar_inte_resten():
    annat = "197bf446-464d-430e-91e0-48d680ace4b1"
    fake = Fake(tar_av({f"{annat}.metadata": b"{trasig", f"{DOK}.metadata": b"{}"}))
    assert list(Platta(fake).metadata()) == [DOK]


def test_content_ber_bara_om_angivna_id():
    fake = Fake(tar_av({f"{DOK}.content": b'{"pageCount": 1}'}))
    assert Platta(fake).content([DOK]) == {DOK: {"pageCount": 1}}
    assert DOK in fake.kommandon[0] and "*" not in fake.kommandon[0]


def test_content_utan_id_ror_inte_plattan():
    fake = Fake()
    assert Platta(fake).content([]) == {}
    assert fake.kommandon == []


@pytest.mark.parametrize("ont", ["x; rm -rf /", "../..", "$(reboot)", "", DOK + " " + DOK, DOK.upper()])
def test_ogiltigt_id_stoppas_innan_nagot_kor(ont):
    fake = Fake()
    with pytest.raises(OgiltigtId):
        Platta(fake).sida(ont, SIDA)
    with pytest.raises(OgiltigtId):
        Platta(fake).sida(DOK, ont)
    with pytest.raises(OgiltigtId):
        Platta(fake).content([ont])
    assert fake.kommandon == []


def test_sida_hamtar_ratt_fil():
    fake = Fake(b"rm-data")
    assert Platta(fake).sida(DOK, SIDA) == b"rm-data"
    assert f"{DOK}/{SIDA}.rm" in fake.kommandon[0]


def test_skrivna_sidor_tolkar_filistan_och_ignorerar_annat():
    fake = Fake(f"./{DOK}/{SIDA}.rm 123 456\n./{DOK}/ond.rm 1 2\n./konstig.rm 1 2\n./{DOK}/{SIDA}.rm\n".encode())
    assert Platta(fake).skrivna_sidor([DOK]) == {(DOK, SIDA): "123-456"}


def test_manga_dokument_delas_upp_i_flera_anrop():
    ids = [f"3d4e2bd7-4998-4556-8876-{i:012x}" for i in range(450)]
    fake = Fake(tar_av({}))
    Platta(fake).content(ids)
    assert len(fake.kommandon) == 3
    assert all(k.count(".content") <= 200 for k in fake.kommandon)


def test_inga_kommandon_kan_skriva_pa_plattan():
    fake = Fake(tar_av({}))
    p = Platta(fake)
    p.metadata()
    p.content([DOK])
    p.sida(DOK, SIDA)
    p.skrivna_sidor([DOK])
    p.pdf(DOK)
    for k in fake.kommandon:
        for ord_ in (" rm ", ">", "mount", "mv ", "cp ", "sed ", "chmod", "tee", " of="):
            assert ord_ not in k


def test_ssh_far_inte_lasa_mcp_servens_stdin(monkeypatch):
    sedda = {}

    def fanga(argv, **kwargs):
        sedda.update(kwargs)
        return subprocess.CompletedProcess(argv, 0, stdout=tar_av({}), stderr=b"")
    monkeypatch.setattr(subprocess, "run", fanga)
    Platta.over_ssh("10.11.99.1", "C:/nyckel").metadata()
    assert sedda["stdin"] == subprocess.DEVNULL


@pytest.mark.parametrize("fel", [
    subprocess.CalledProcessError(255, "ssh", stderr=b"hemlig detalj"),
    subprocess.TimeoutExpired("ssh", 1),
    FileNotFoundError("ssh"),
])
def test_ssh_fel_blir_begripligt_fel_utan_detaljer(monkeypatch, fel):
    def kasta(*a, **k):
        raise fel
    monkeypatch.setattr(subprocess, "run", kasta)
    with pytest.raises(PlattanSvararInte) as e:
        Platta.over_ssh("10.11.99.1", "C:/nyckel").metadata()
    assert "hemlig detalj" not in str(e.value)


def test_wifi_adressen_provas_mot_plattans_nyckel_fran_usb():
    argv = ssh_argv("192.168.1.50", "nyckel", "true")
    assert "HostKeyAlias=10.11.99.1" in argv and argv[-2] == "root@192.168.1.50"


def test_usb_gar_fore_wifi():
    assert valj_vard(["usb", "wlan"], lambda _: True) == "usb"


def test_wifi_tar_over_nar_usb_ar_tyst():
    assert valj_vard(["usb", "wlan"], lambda v: v == "wlan") == "wlan"


def test_tyst_platta_ger_forsta_adressen():
    assert valj_vard(["usb", "wlan"], lambda _: False) == "usb"


def test_ensam_adress_provas_inte():
    def kontakt(_):
        raise AssertionError("En ensam adress ska inte provas.")
    assert valj_vard(["usb"], kontakt) == "usb"


def test_adressen_valjs_vid_varje_anrop(monkeypatch):
    kontakter = iter([True, False, True])
    anrop = []

    def kor(argv, **_):
        anrop.append(argv[-2])
        return subprocess.CompletedProcess(argv, 0, stdout=b"")
    monkeypatch.setattr(subprocess, "run", kor)
    platta = Platta.over_ssh(["usb", "wlan"], "nyckel", kontakt=lambda _: next(kontakter))
    platta.os_version()
    platta.os_version()
    assert anrop == ["root@usb", "root@wlan"]


def test_ssh_binaren_gar_att_valja(monkeypatch):
    monkeypatch.setenv("REMARKABLE_SSH", r"C:\Git-snabb\usr\bin\ssh.exe")
    assert ssh_argv("10.11.99.1", "nyckel", "ls")[0] == r"C:\Git-snabb\usr\bin\ssh.exe"


def test_utan_val_anvands_ssh_pa_path(monkeypatch):
    monkeypatch.delenv("REMARKABLE_SSH", raising=False)
    assert ssh_argv("10.11.99.1", "nyckel", "ls")[0] == "ssh"


def test_emulatorns_port_far_egen_vardnyckel(monkeypatch):
    """Emulatorn på en annan port är en annan enhet. Plattans nyckel från USB gäller inte där."""
    monkeypatch.setenv("REMARKABLE_SSH_PORT", "2222")
    argv = ssh_argv("127.0.0.1", "nyckel", "true")
    assert argv[argv.index("-p") + 1] == "2222"
    assert "HostKeyAlias=127.0.0.1:2222" in argv and "HostKeyAlias=10.11.99.1" not in argv


def test_utan_port_anvands_22_och_plattans_nyckel(monkeypatch):
    monkeypatch.delenv("REMARKABLE_SSH_PORT", raising=False)
    argv = ssh_argv("10.11.99.1", "nyckel", "true")
    assert "-p" not in argv and "HostKeyAlias=10.11.99.1" in argv


def test_kontakten_provas_pa_vald_port(monkeypatch):
    monkeypatch.setenv("REMARKABLE_SSH_PORT", "2222")
    provade = []

    class Uppkoppling:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    def koppla(adress, timeout):
        provade.append(adress)
        return Uppkoppling()
    monkeypatch.setattr(socket, "create_connection", koppla)
    assert svarar("127.0.0.1")
    assert provade == [("127.0.0.1", 2222)]


def test_ogiltig_port_nekas(monkeypatch):
    monkeypatch.setenv("REMARKABLE_SSH_PORT", "22; rm")
    with pytest.raises(ValueError):
        ssh_argv("127.0.0.1", "nyckel", "true")
