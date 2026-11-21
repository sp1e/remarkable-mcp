"""Plattprovet. Fångar att ett ändrat OS slår ut en funktion utan att provet säger vilken."""
import json

from rm_fabrik import Lager, linje, rm_fil
from test_tjanst import JOBB as JOBB_I_TJANST, FalskPlatta
from remarkable_mcp.lager import Textlager
from remarkable_mcp.platta import Platta
from remarkable_mcp.prov import (FEL, OK, RIDDLE, RITPLATTA, SPARREN, TESTAD_OS, UPPLADDNING, VARNING, Utfall,
                                 huvudstatus, kontrollera_dd, kontrollera_enheter, kontrollera_lasning, kontrollera_logg,
                                 kontrollera_metadata, kontrollera_os, kontrollera_pdf, kontrollera_rm,
                                 kontrollera_sparren, kontrollera_stat, kontrollera_verktyg, kontrollera_webb,
                                 helt_prov, per_funktion, runda, skrivprov)
from remarkable_mcp.tjanst import Anteckningar

DOK = "3d4e2bd7-4998-4556-8876-b95c0d4abb2c"
JOBB = "9938860f-7d48-4831-938d-4e41a5ed40a5"
MAPP = "6842d250-e2cb-4533-ace3-71a5e7bb60e4"
OPPNAD = f"00:10 rm.documentlockmanager   Opening document in unlocked mode: {DOK} (run x.cpp:1)"


def test_testad_version_ar_ok():
    assert kontrollera_os({"os": f'"{TESTAD_OS}"'}).status == OK


def test_ny_version_ger_varning_med_versionen():
    utfall = kontrollera_os({"os": '"3.30.0.1"'})
    assert utfall.status == VARNING and "3.30.0.1" in utfall.besked


def test_oppen_bok_ur_loggen():
    assert kontrollera_logg({"app": "12", "journal": "1", "logg": OPPNAD}).status == OK


def test_ingen_oppnad_bok_ar_ingen_slutsats():
    assert kontrollera_logg({"app": "12", "journal": "1", "logg": ""}).status == VARNING


def test_andrad_loggrad_slar_ut_riddle():
    utfall = kontrollera_logg({"app": "12", "journal": "1", "logg": f"Opening document in new way {DOK}"})
    assert utfall.status == FEL and RIDDLE in utfall.funktioner and "avgöra" in utfall.besked


def test_tyst_journal_slar_ut_riddle():
    assert kontrollera_logg({"app": "12", "journal": "0", "logg": ""}).status == FEL


def test_stoppad_app_slar_ut_riddle():
    assert kontrollera_logg({"app": "", "journal": "1", "logg": ""}).status == FEL


def test_stat_med_ratt_form():
    assert kontrollera_stat({"stat": "/home/root/x 4096 1762500000"}).status == OK


def test_stat_med_ny_form_ar_fel():
    assert kontrollera_stat({"stat": "stat: unrecognized option"}).status == FEL


def test_dd_lamnar_ratt_antal_byte():
    assert kontrollera_dd({"dd": "32"}).status == OK
    assert kontrollera_dd({"dd": "0"}).status == FEL


def test_pennenheterna_stammer():
    assert kontrollera_enheter({"enheter": "Elan marker input\nElan touch input"}).status == OK


def test_flyttad_pennenhet_slar_ut_riddle_och_ritplattan():
    utfall = kontrollera_enheter({"enheter": "Elan touch input\nElan marker input"})
    assert utfall.status == FEL and {RIDDLE, RITPLATTA} <= set(utfall.funktioner)


def test_saknat_verktyg_namns():
    utfall = kontrollera_verktyg({"verktyg": "tar\ndd\nfind\njournalctl\npidof\ngrep"})
    assert utfall.status == FEL and "stat" in utfall.besked


def post(namn, typ="DocumentType", foralder=""):
    return {"type": typ, "visibleName": namn, "parent": foralder}


def test_hel_metadata():
    assert kontrollera_metadata({DOK: post("Idéer")}).status == OK


def test_saknat_foraldrafalt_gor_sparren_opalitlig():
    utfall = kontrollera_metadata({DOK: {"type": "DocumentType", "visibleName": "Idéer"}})
    assert utfall.status == FEL and SPARREN in utfall.funktioner


def test_mallar_behover_inte_foralder():
    assert kontrollera_metadata({DOK: {"type": "TemplateType", "visibleName": "Rutnät"}}).status == OK


METADATA = {MAPP: post("Jobb", "CollectionType"), JOBB: post("Lönesamtal", foralder=MAPP), DOK: post("Idéer")}


def test_sparrat_dokument_syns_inte():
    assert kontrollera_sparren(METADATA, {DOK}, {"Jobb"}).status == OK


def test_sparrat_dokument_i_listan_ar_fel_utan_titel():
    utfall = kontrollera_sparren(METADATA, {DOK, JOBB}, {"Jobb"})
    assert utfall.status == FEL and "Lönesamtal" not in utfall.besked and JOBB not in utfall.besked


def test_utan_sparr_ar_ingen_slutsats():
    assert kontrollera_sparren(METADATA, {DOK, JOBB}, set()).status == VARNING


def test_rm_version_6():
    assert kontrollera_rm([rm_fil(Lager([linje(0, 0, 100, 100)]))]).status == OK


def test_rm_ny_version_ar_fel():
    data = rm_fil(Lager([linje(0, 0, 100, 100)])).replace(b"version=6", b"version=7")
    utfall = kontrollera_rm([data])
    assert utfall.status == FEL and "7" in utfall.besked


def test_inga_skrivna_sidor_ar_ingen_slutsats():
    assert kontrollera_rm([]).status == VARNING


def pdf(redir):
    return {"fileType": "pdf", "cPages": {"pages": [
        {"id": "s1", "idx": {"value": "ba"}, **({"redir": {"value": 0}} if redir else {})}]}}


def test_redir_finns():
    assert kontrollera_pdf([pdf(True)]).status == OK


def test_redir_saknas_i_alla_pdf_er():
    assert kontrollera_pdf([pdf(False)]).status == FEL


def test_utan_pdf_ar_ingen_slutsats():
    assert kontrollera_pdf([]).status == VARNING


def test_webben_svarar():
    assert kontrollera_webb(lambda: True).status == OK


def test_tyst_webb_slar_ut_uppladdning():
    utfall = kontrollera_webb(lambda: False)
    assert utfall.status == VARNING and UPPLADDNING in utfall.funktioner


def test_per_funktion_samlar_fel_och_varningar():
    samlat = per_funktion([Utfall("a", OK, "bra", (RIDDLE,)), Utfall("b", FEL, "trasig", (RIDDLE, RITPLATTA))])
    assert samlat[RIDDLE] == ["trasig"] and samlat[RITPLATTA] == ["trasig"]


def test_funktion_utan_fel_blir_tom():
    assert per_funktion([Utfall("a", OK, "bra", (RIDDLE,))])[RIDDLE] == []


def test_huvudstatus_ar_varsta_utfallet():
    assert huvudstatus([Utfall("a", OK, "x"), Utfall("b", VARNING, "y")]) == 0
    assert huvudstatus([Utfall("a", OK, "x"), Utfall("b", FEL, "y")]) == 1


class Provplatta:
    def __init__(self, version):
        self.version = version

    def os_version(self):
        return self.version


def rundan(tmp_path, version, resultat=(), dag="2026-11-07"):
    return runda(Provplatta(version), lambda: list(resultat), tmp_path / "prov.json", dag)


def test_forsta_rundan_ar_tyst_utan_fel(tmp_path):
    assert rundan(tmp_path, "3.29.1.0") == []
    assert json.loads((tmp_path / "prov.json").read_text(encoding="utf-8"))["os"] == "3.29.1.0"


def test_ny_version_rapporteras_en_gang(tmp_path):
    rundan(tmp_path, "3.29.1.0")
    assert "3.30.0.1" in rundan(tmp_path, "3.30.0.1")[0]
    assert rundan(tmp_path, "3.30.0.1") == []


def test_fel_rapporteras_en_gang_per_dag(tmp_path):
    trasig = [Utfall("a", FEL, "boken går inte att avgöra", (RIDDLE,))]
    assert rundan(tmp_path, "3.29.1.0", trasig) == [f"{RIDDLE}: boken går inte att avgöra"]
    assert rundan(tmp_path, "3.29.1.0", trasig) == []
    assert rundan(tmp_path, "3.29.1.0", trasig, dag="2026-11-08") == [f"{RIDDLE}: boken går inte att avgöra"]


def test_samma_dag_kor_inget_helt_prov(tmp_path):
    rundan(tmp_path, "3.29.1.0")

    def sprangs():
        raise AssertionError("Provet ska bara köras en gång per dag.")
    assert runda(Provplatta("3.29.1.0"), sprangs, tmp_path / "prov.json", "2026-11-07") == []


def test_varning_nar_inte_rundan(tmp_path):
    assert rundan(tmp_path, "3.29.1.0", [Utfall("a", VARNING, "USB-webben svarar inte", (UPPLADDNING,))]) == []


def test_skrivprovet_kraver_oppen_bok():
    ritat = []
    utfall = skrivprov(lambda: False, lambda: {}, lambda: ritat.append(1))
    assert utfall.status == FEL and not ritat


def test_skrivprovet_ser_att_filen_andras():
    stamplar = iter([{"s": "1-1"}, {"s": "1-1"}, {"s": "2-2"}])
    assert skrivprov(lambda: True, lambda: next(stamplar), lambda: None, vanta=lambda _: None).status == OK


def test_skrivprovet_faller_nar_filen_star_still():
    utfall = skrivprov(lambda: True, lambda: {"s": "1-1"}, lambda: None, vanta=lambda _: None, forsok=3)
    assert utfall.status == FEL and RIDDLE in utfall.funktioner


def test_fakta_delas_i_sektioner():
    platta = Platta(lambda _: b'@@ os\n"3.29.1.0"\n@@ app\n12\n@@ tom\n@@ enheter\na\nb\n')
    assert platta.fakta() == {"os": '"3.29.1.0"', "app": "12", "tom": "", "enheter": "a\nb"}


def skript() -> str:
    kommandon = []

    def kor(kommando):
        kommandon.append(kommando)
        return b""
    Platta(kor).fakta()
    return kommandon[0]


def test_faktaskriptet_andrar_inget():
    text = skript()
    for ord_ in (" rm ", " mv ", " > /", ">>", "tee ", "mount -", "systemctl start", "systemctl stop", "reboot"):
        assert ord_ not in text


def test_faktaskriptet_tar_bara_uppdateringsnycklar_ur_appens_installningar():
    rad = next(r for r in skript().splitlines() if "xochitl.conf" in r)
    assert "grep" in rad and "update" in rad and "cat " not in rad


def test_storlekar_summerar_per_dokument():
    svar = f"12\t{DOK}\n3\t{DOK}.metadata\n1\t{DOK}.content\n".encode()
    assert Platta(lambda _: svar).storlekar([DOK]) == {DOK: 16}


class Hel(FalskPlatta):
    def fakta(self):
        return {"os": f'"{TESTAD_OS}"', "app": "12", "journal": "1", "logg": OPPNAD, "stat": "/x 4 1", "dd": "32",
                "enheter": "Elan marker input\nElan touch input", "verktyg": "tar dd stat find journalctl pidof grep",
                "maps": "karta"}

    def storlekar(self, ids):
        return dict.fromkeys(ids, 10)

    def skarmadress(self):
        return 0x1000


def prov(platta, tmp_path, sparrade):
    return helt_prov(platta, Anteckningar(platta, Textlager(tmp_path / "t.json"), sparrade, tmp_path), sparrade, lambda: True)


def test_helt_prov_pa_frisk_platta(tmp_path):
    utfall, matning = prov(Hel(), tmp_path, {"Jobb"})
    assert huvudstatus(utfall) == 0
    assert not per_funktion(utfall)["Riddle"]
    assert matning["maps"] == "karta" and matning["storlek_kb"]["dokument"] == 2


def test_matpaketet_utelamnar_loggens_dokument_id(tmp_path):
    assert "logg" not in prov(Hel(), tmp_path, {"Jobb"})[1]


def test_omdopt_sparrmapp_stoppar_innan_innehall_lases(tmp_path):
    platta = Hel()
    utfall, _ = prov(platta, tmp_path, {"Ingen sådan mapp"})
    assert huvudstatus(utfall) == 1 and not platta.begarda_content and not platta.begarda_sidor


def test_provet_laser_aldrig_sparrat_innehall(tmp_path):
    platta = Hel()
    prov(platta, tmp_path, {"Jobb"})
    assert JOBB_I_TJANST not in platta.begarda_content
    assert not any(dok == JOBB_I_TJANST for dok, _ in platta.begarda_sidor)


class _Sidtjanst:
    def __init__(self, sidor):
        self._sidor = sidor
        self.lasta = []

    def lista(self):
        return [{"id": id_, "sidor": sidor} for id_, sidor in self._sidor.items()]

    def sida(self, id_, nummer):
        self.lasta.append((id_, nummer))


def test_lasningen_visar_forlopp_per_dokument():
    rader = []
    tjanst = _Sidtjanst({"a": 2, "b": 1})
    utfall = kontrollera_lasning(tjanst, True, rader.append)
    assert rader == ["Dokument 1 av 2: 2 sidor", "Dokument 2 av 2: 1 sidor"]
    assert utfall.status == OK
    assert len(tjanst.lasta) == 3


def test_lasningen_klarar_sig_utan_forlopp():
    assert kontrollera_lasning(_Sidtjanst({"a": 1}), False).status == OK


def test_bada_matta_versionerna_ar_testade():
    from remarkable_mcp.prov import TESTADE_OS
    assert all(kontrollera_os({"os": f'"{v}"'}).status == OK for v in TESTADE_OS)
    assert {"3.29.1.0", "3.30.0.108"} <= set(TESTADE_OS)
