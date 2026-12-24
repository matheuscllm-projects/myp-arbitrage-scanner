"""Rodada 2 sobre o 9481a35: identidade da oferta (página, produto, acabamento), releitura pela "Updated" e margem
sem verde em oferta a conferir ou com referência só do MYP. Offline."""
import pytest
from openpyxl import load_workbook

from margin import COL_MARGEM
from myp_arbitrage_scanner import generate_xlsx
from test_precos_rodada_b import R, V, _agrega, _linha

ANTES, DEPOIS = "2026-12-24 09:00", "2026-12-24 10:00"


def _l(status, preco=60.0, lido="", **kw):
    return _linha(status, preco, last_updated=lido, **{"myp_finish": "Normal", **kw})


@pytest.mark.parametrize("chunks", [
    [[_l(R)], [_l(V)]], [[_l(V)], [_l(R)]], [[_l("")], [_l(V)]], [[_l(R), _l(V)]],
    [[_l(V, lido=DEPOIS)], [_l(R, lido=ANTES)]]])
def test_mesma_oferta_e_mesmo_preco_sai_uma_e_a_duvida_vence(monkeypatch, tmp_path, chunks):
    # 24/12: a leitura com dúvida vence a limpa; com data nas duas, vale a mais nova
    esperado = V if chunks[0][0].last_updated else R
    assert _agrega(monkeypatch, tmp_path, *chunks) == [(esperado, 60.0)]


@pytest.mark.parametrize("velha,nova", [(V, R), (R, V), (V, V), (R, R)])
@pytest.mark.parametrize("nova_primeiro", [False, True])
def test_preco_diferente_vale_a_leitura_mais_nova(monkeypatch, tmp_path, velha, nova, nova_primeiro):
    chunks = [[_l(velha, 60.0, ANTES)], [_l(nova, 70.0, DEPOIS)]]
    assert _agrega(monkeypatch, tmp_path, *(chunks[::-1] if nova_primeiro else chunks)) == [(nova, 70.0)]


@pytest.mark.parametrize("a_lido,b_lido", [("", ""), (ANTES, ANTES), (ANTES, ""), ("", DEPOIS), ("ontem", DEPOIS)])
def test_sem_ordem_as_duas_ficam_a_conferir(monkeypatch, tmp_path, a_lido, b_lido):
    for a, b in ((V, R), (R, V), (V, V)):
        got = _agrega(monkeypatch, tmp_path, [_l(a, 60.0, a_lido)], [_l(b, 70.0, b_lido)])
        assert got == [(R, 60.0), (R, 70.0)]


def test_sem_ordem_a_linha_sem_status_tambem_sai_a_conferir(monkeypatch, tmp_path):
    assert _agrega(monkeypatch, tmp_path, [_l(V, 60.0)], [_l("", 70.0)]) == [(R, 60.0), (R, 70.0)]


def test_duas_ofertas_do_mesmo_arquivo_nao_sao_releitura(monkeypatch, tmp_path):
    for a, b in ((V, V), (V, R), (R, R)):
        duas = [_l(a, 60.0, DEPOIS), _l(b, 70.0, DEPOIS)]
        assert _agrega(monkeypatch, tmp_path, duas) == sorted([(a, 60.0), (b, 70.0)])
        assert _agrega(monkeypatch, tmp_path, duas, duas) == sorted([(a, 60.0), (b, 70.0)])
    # uma releitura que só repete uma delas, sem data, não apaga a outra, mas os preços já não batem
    assert _agrega(monkeypatch, tmp_path, [_l(V, 60.0), _l(V, 70.0)], [_l(V, 60.0)]) == [(R, 60.0), (R, 70.0)]


def test_acabamento_anunciado_diferente_sao_duas_ofertas(monkeypatch, tmp_path):
    got = _agrega(monkeypatch, tmp_path, [_l(V, 60.0, ANTES)], [_l(R, 70.0, DEPOIS, myp_finish="Altered Art")])
    assert got == [(R, 60.0), (R, 70.0)]   # mesma página com outro acabamento entre arquivos: as duas saem


def _verde(cell):
    return str(cell.fill.fgColor.rgb).endswith("C6EFCE") and cell.fill.fill_type == "solid"


@pytest.mark.parametrize("status,fonte,verde", [(V, "tcgcsv", True), (R, "tcgcsv", False), (V, "myp_estat", False)])
def test_margem_so_fica_verde_em_oferta_confirmavel_com_referencia_real(tmp_path, status, fonte, verde):
    card = _linha(status, tcg_source=fonte, margin_pct=0.6, product_url="https://x/1")
    xlsx = tmp_path / "x.xlsx"
    generate_xlsx([card], str(xlsx), 0.30)
    wb = load_workbook(xlsx)
    for aba in ("🔥 Deals", "All EN Cards", "🏆 Top 50 Margin"):
        ws = wb[aba]
        col = [c.value for c in ws[1]].index(COL_MARGEM) + 1
        assert _verde(ws.cell(row=2, column=col)) is verde, aba
    assert _verde(wb["🔥 Deals"].cell(row=2, column=1)) is verde
