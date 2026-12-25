"""r10: pré-venda não é versão, ano só no anúncio vai a conferir, Nidoran♀ e Nidoran♂ são cartas diferentes."""
import pytest

import finish_rule as F


def _motivos(oferta, produto, neutro="151 029/165"):
    return F.check([""], oferta, produto, {"Normal"}, {"Normal": 1.0}, offer=oferta, neutral=neutro)[1]


@pytest.mark.parametrize("h1", ["[Pré-Venda] Goku - FB01-001", "[Pre-Order] Goku - FB01-001", "Goku (Pré Venda)"])
def test_pre_venda_nao_e_versao(h1):
    assert _motivos(F.offer_words(h1, "Goku"), "Goku", "FB01-001") == []


@pytest.mark.parametrize("oferta,produto,neutro", [
    ("Pikachu 2021", "Pikachu", "SV 10/191"),
    ("Pikachu (10/191) Pikachu 2021", "Pikachu", "SV 10/191"),
])
def test_ano_so_no_anuncio_vai_a_conferir(oferta, produto, neutro):
    assert any("2021" in m for m in _motivos(oferta, produto, neutro))


@pytest.mark.parametrize("oferta,produto,neutro", [
    ("Pikachu 2021", "Pikachu", "McDonald's Collection 2021 10/25"),     # ano da edição
    ("Pikachu (199/2021)", "Pikachu", "Promos"),                         # número que parece ano
    ("Pikachu 2021", "Pikachu (2021)", "SV"),                            # ano dos dois lados
])
def test_ano_explicado_nao_e_duvida(oferta, produto, neutro):
    assert not any("2021" in m for m in _motivos(oferta, produto, neutro))


@pytest.mark.parametrize("oferta", ["Nidoran♀", "Nidoran F", "Nidoran (fêmea)"])
def test_nidoran_mesmo_sexo_sai_limpo(oferta):
    assert _motivos(oferta, "Nidoran♀") == []


def test_nidoran_sexo_trocado_vai_a_conferir():
    assert _motivos("Nidoran♀", "Nidoran♂")


def test_planilha_r9_e_recusada():
    with pytest.raises(ValueError):
        F.require_rule([F.RULE_COLUMN], rows=[["r9"]])
