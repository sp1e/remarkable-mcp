"""Schack i boken. Fångar ett olagligt drag som spelas, ett parti som glöms och ett svar från Claude som bryter reglerna."""
import chess

from remarkable_mcp.schack import Parti, spela, uppdrag


def test_lagligt_drag_spelas_och_claude_svarar(tmp_path):
    parti = Parti(tmp_path / "schack.json")
    assert spela(parti, "DRAG e4\nSVAR e5") == "e4 e5"
    assert parti.brade().fullmove_number == 2


def test_olagligt_drag_spelas_inte(tmp_path):
    parti = Parti(tmp_path / "schack.json")
    svar = spela(parti, "DRAG Ke2\nSVAR e5")
    assert svar.startswith("Illegal move: Ke2")
    assert parti.brade().fen() == chess.STARTING_FEN


def test_claudes_olagliga_svar_byts_mot_ett_lagligt(tmp_path):
    parti = Parti(tmp_path / "schack.json")
    svar = spela(parti, "DRAG e4\nSVAR Qh4")
    vitt, svart = svar.split()
    assert vitt == "e4" and parti.brade().turn == chess.WHITE and svart != "Qh4"


def test_partiet_overlever_omstart(tmp_path):
    spela(Parti(tmp_path / "schack.json"), "DRAG d4\nSVAR d5")
    assert Parti(tmp_path / "schack.json").brade().fullmove_number == 2


def test_nytt_parti_borjar_om(tmp_path):
    parti = Parti(tmp_path / "schack.json")
    spela(parti, "DRAG d4\nSVAR d5")
    assert spela(parti, "NYTT") == "New game. You are white."
    assert parti.brade().fen() == chess.STARTING_FEN


def test_olasligt_svar_andrar_inget(tmp_path):
    parti = Parti(tmp_path / "schack.json")
    assert spela(parti, "I cannot read that.") == "I could not read your move."
    assert parti.brade().fen() == chess.STARTING_FEN


def test_matt_avslutar_partiet(tmp_path):
    parti = Parti(tmp_path / "schack.json")
    for svar in ("DRAG f3\nSVAR e5", ):
        spela(parti, svar)
    assert spela(parti, "DRAG g4\nSVAR Qh4").endswith("Checkmate.")


def test_uppdraget_ger_claude_stallningen_och_de_lagliga_dragen(tmp_path):
    text = uppdrag(Parti(tmp_path / "schack.json"))
    assert chess.STARTING_FEN in text and "Nf3" in text
