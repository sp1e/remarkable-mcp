"""De dagliga jobben i inkorgens vakt. Fångar ett morgonblad som kommer två gånger samma dag, ett jobb som aldrig
körs när datorn var avstängd vid utsatt tid, ett fel som får vakten att försöka varje runda och en markering som
glöms vid omstart."""
from datetime import datetime, timedelta

from remarkable_mcp.dagligt import Dagligt, Jobb, avskrift_dags, morgon_dags


def jobb(namn, dags, fel=None):
    korningar = []

    def kor(nu):
        korningar.append(nu)
        if fel:
            raise fel
    kor.korningar = korningar  # type: ignore[attr-defined]
    return Jobb(namn, dags, kor)


def test_morgonbladet_kors_forsta_rundan_efter_fem_och_bara_en_gang_per_dag(tmp_path):
    j = jobb("morgonblad", morgon_dags)
    dagligt = Dagligt(tmp_path / "dagligt.json", [j])
    dagligt.runda(datetime(2026, 11, 23, 11, 16))
    dagligt.runda(datetime(2026, 11, 23, 11, 17))
    assert len(j.kor.korningar) == 1


def test_morgonbladet_vantar_till_fem(tmp_path):
    j = jobb("morgonblad", morgon_dags)
    Dagligt(tmp_path / "dagligt.json", [j]).runda(datetime(2026, 11, 23, 4, 30))
    assert j.kor.korningar == []


def test_morgonbladet_kommer_igen_nasta_dag(tmp_path):
    j = jobb("morgonblad", morgon_dags)
    dagligt = Dagligt(tmp_path / "dagligt.json", [j])
    dagligt.runda(datetime(2026, 11, 23, 22, 0))
    dagligt.runda(datetime(2026, 11, 24, 6, 0))
    assert len(j.kor.korningar) == 2


def test_avskriften_kors_igen_forst_efter_tjugo_timmar(tmp_path):
    j = jobb("avskrift", avskrift_dags)
    dagligt = Dagligt(tmp_path / "dagligt.json", [j])
    start = datetime(2026, 11, 23, 8, 0)
    dagligt.runda(start)
    dagligt.runda(start + timedelta(hours=19))
    dagligt.runda(start + timedelta(hours=20))
    assert len(j.kor.korningar) == 2


def test_markeringen_overlever_en_omstart_av_vakten(tmp_path):
    fil = tmp_path / "dagligt.json"
    Dagligt(fil, [jobb("morgonblad", morgon_dags)]).runda(datetime(2026, 11, 23, 7, 0))
    efter = jobb("morgonblad", morgon_dags)
    Dagligt(fil, [efter]).runda(datetime(2026, 11, 23, 9, 0))
    assert efter.kor.korningar == []


def test_ett_misslyckat_jobb_markeras_inte_och_far_vila_innan_nasta_forsok(tmp_path):
    j = jobb("morgonblad", morgon_dags, fel=OSError("ingen kabel"))
    dagligt = Dagligt(tmp_path / "dagligt.json", [j])
    nu = datetime(2026, 11, 23, 7, 0)
    dagligt.runda(nu)
    dagligt.runda(nu + timedelta(minutes=5))
    dagligt.runda(nu + timedelta(minutes=11))
    assert len(j.kor.korningar) == 2


def test_ett_fel_i_ett_jobb_stoppar_inte_nasta(tmp_path):
    trasigt = jobb("morgonblad", morgon_dags, fel=OSError("ingen kabel"))
    avskrift = jobb("avskrift", avskrift_dags)
    Dagligt(tmp_path / "dagligt.json", [trasigt, avskrift]).runda(datetime(2026, 11, 23, 7, 0))
    assert len(avskrift.kor.korningar) == 1


def test_trasig_markeringsfil_kor_jobben_i_stallet_for_att_krascha(tmp_path):
    fil = tmp_path / "dagligt.json"
    fil.write_text("{inte json", encoding="utf-8")
    j = jobb("avskrift", avskrift_dags)
    Dagligt(fil, [j]).runda(datetime(2026, 11, 23, 7, 0))
    assert len(j.kor.korningar) == 1
