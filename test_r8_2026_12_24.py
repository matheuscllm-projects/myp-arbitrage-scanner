"""r8: aviso de referência sem checagem de vendas, comum mais cara que versão "(...)", terminal respeita o corte,
termos de versão novos e revalidação só com planilha da regra atual. Preços inventados, offline."""
import logging

import pytest
from openpyxl import Workbook

import finish_rule as F
import myp_arbitrage_scanner as m
from test_revisao_2026_12_22 import _card, _duas_versoes

AVISO = "Preço de referência sem checagem de vendas recentes"


def _motivos(titulo, produto="Pikachu - 1/100", irmas=()):
    return F.check([""], titulo, produto, {"Normal"}, {"Normal": 10.0}, irmas)[1]


def test_comum_mais_cara_que_versao_entre_parenteses_vai_a_conferir():
    assert F.VERSION_DEARER in _motivos("Pikachu", irmas=[("Pikachu (Cosmos Holo) - 1/100", 5.0)])
    assert _motivos("Pikachu", irmas=[("Pikachu (Cosmos Holo) - 1/100", 50.0)]) == []


@pytest.mark.parametrize("titulo", ["Pikachu Gold", "Pikachu Galaxy Holo", "Pikachu Championship",
                                    "Pikachu World Championships", "Pikachu Anniversary", "Goku Box Topper",
                                    "Goku SPR", "Luffy Wanted Poster", "Pikachu Metal Card"])
def test_termo_de_versao_sozinho_vai_a_conferir(titulo):
    assert _motivos(titulo, produto=titulo.split()[0])


@pytest.mark.parametrize("nome", ["Goldeen", "Golden Potion", "Gholdengo", "Gold Potion", "Galaxy Cyclone"])
def test_nome_de_carta_nao_vira_termo_de_versao(nome):
    assert _motivos(nome, produto=nome) == []


def test_terminal_nao_chama_de_deal_a_linha_abaixo_do_corte(monkeypatch, caplog):
    monkeypatch.setattr(m, "fetch_usd_brl", lambda s: 5.0)
    sc = _duas_versoes([("50,00", "Reverse"), ("900,00", "Normal")])
    with caplog.at_level(logging.INFO):
        cards = sc.scan()
    assert any(c.myp_lowest_en_nm == 900 for c in cards)                       # a linha não some
    assert "DEAL (outro" not in caplog.text and sc._stats["finish_variant_deals"] == 0


def test_revalidacao_recusa_planilha_sem_a_coluna_da_regra(monkeypatch, tmp_path):
    from scripts import revalidate_deals as R
    monkeypatch.setattr(R, "MYPScraper", lambda *a, **k: None)
    wb = Workbook()
    wb.active.title = "🔥 Deals"
    wb.active.append(["Card Name", "URL"])
    wb.save(tmp_path / "velha.xlsx")
    with pytest.raises(ValueError, match="refaça o scan"):
        R.revalidate(tmp_path / "velha.xlsx", tmp_path / "saida.xlsx")
    assert not (tmp_path / "saida.xlsx").exists()


@pytest.mark.parametrize("jogo", ["myp", "dbz", "op"])
def test_entregas_avisam_no_topo_que_nao_ha_checagem_de_vendas(tmp_path, jogo):
    xlsx, md = str(tmp_path / "a.xlsx"), tmp_path / "a.md"
    if jogo == "myp":
        m.generate_xlsx([_card()], xlsx, 0.30)
        __import__("myp_summary").build_markdown(xlsx, str(md), "daily")
    else:
        getattr(__import__(f"myp_{jogo}_scanner"), f"generate_{jogo}_xlsx")([], [], xlsx, threshold=0.30, fx=5.0)
        __import__(f"myp_{jogo}_summary").build_markdown(xlsx, str(md))
    text = md.read_text(encoding="utf-8")
    assert "> " + AVISO in text and text.index(AVISO) < text.index("**Cards")


def test_variacao_numerada_depois_de_cerquilha_nao_some():
    assert _motivos("Pikachu #2.2") and _motivos("Pikachu #2.2 (1/100)")
