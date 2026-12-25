"""Parecer da r4 (8d03464), P2-a a P2-d: o consolidado junta todas as leituras da mesma oferta e decide
uma vez; o resultado não depende da ordem dos arquivos. Offline."""
from itertools import permutations

import pytest
from openpyxl import load_workbook

from myp_summary import SEM_ORDEM
from test_precos_rodada_b import R, V, _agrega, _linha

A, B, C = "2026-12-24 09:00", "2026-12-24 10:00", "2026-12-24 11:00"


def _l(status, preco=60.0, lido="", **kw):
    return _linha(status, preco, last_updated=lido, **{"myp_finish": "Normal", **kw})


def _todas_as_ordens(monkeypatch, tmp_path, arquivos, esperado):
    for ordem in permutations(arquivos):
        assert _agrega(monkeypatch, tmp_path, *ordem) == esperado, [[(c.match_status, c.myp_lowest_en_nm,
                                                                      c.last_updated) for c in a] for a in ordem]
        ws = load_workbook(tmp_path / "full.xlsx")["A conferir"]
        col = [c.value for c in ws[1]].index("A conferir")
        motivos = [r[col] for r in ws.iter_rows(min_row=2, values_only=True)]
        assert len(motivos) == sum(s != V for s, _ in esperado) and all(motivos), motivos


@pytest.mark.parametrize("arquivos,esperado", [
    # (a) há ordem: vale o arquivo mais novo, com o estado dele
    ([[_l(V, 60.0, A)], [_l(V, 60.0, C)], [_l(V, 70.0, B)]], [(V, 60.0)]),
    ([[_l(V, 50.0, A)], [_l(V, 50.0, C)], [_l(V, 50.0, B)]], [(V, 50.0)]),
    ([[_l(V, 60.0, A)], [_l(R, 60.0, B)]], [(R, 60.0)]),
    # (b) sem data, preços diferentes: todas a conferir
    ([[_l(V, 60.0)], [_l(V, 70.0)], [_l(V, 70.0)]], [(R, 60.0), (R, 70.0)]),
    ([[_l(R, 60.0)], [_l(R, 70.0)], [_l(V, 80.0)]], [(R, 60.0), (R, 70.0), (R, 80.0)]),
    # (c) nenhuma some sem aparecer na lista
    ([[_l(V, 60.0)], [_l("", 70.0)]], [(R, 60.0), (R, 70.0)]),
    ([[_l(V, 60.0, margin_pct=0.5)], [_l(R, 70.0, margin_pct=0.1)]], [(R, 60.0), (R, 70.0)]),
    # (d) várias ofertas num arquivo, sem ordem
    ([[_l(V, 60.0), _l(V, 70.0)], [_l(V, 80.0)]], [(R, 60.0), (R, 70.0), (R, 80.0)]),
    ([[_l(V, 60.0), _l(V, 70.0)], [_l(V, 60.0), _l(V, 80.0)]], [(R, 60.0), (R, 70.0), (R, 80.0)]),
])
def test_parecer_r4_em_todas_as_ordens(monkeypatch, tmp_path, arquivos, esperado):
    _todas_as_ordens(monkeypatch, tmp_path, arquivos, esperado)


def test_leitura_mais_nova_suspeita_vence_a_limpa(monkeypatch, tmp_path):
    arquivos = [[_l(V, 60.0, A)], [_l(V, 60.0, B, tcg_suspect=True)]]
    for ordem in permutations(arquivos):
        _agrega(monkeypatch, tmp_path, *ordem)
        assert load_workbook(tmp_path / "full.xlsx")["🔥 Deals"].max_row == 1


@pytest.mark.parametrize("arquivos,esperado", [
    # mesmo preço no MYP e referências diferentes, sem data: não há como saber a margem
    ([[_l(V, 60.0, tcg_real_usd=20.0)], [_l(V, 60.0, tcg_real_usd=40.0)]], [(R, 60.0)]),
    # a disputa de preço não faz a página deixar de ter oferta confirmada
    ([[_l("", 50.0, tcg_product_id=None, tcg_finish="", myp_finish="")], [_l(V, 70.0)], [_l(V, 80.0)]],
     [(R, 50.0), (R, 70.0), (R, 80.0)]),
])
def test_referencia_diferente_e_pagina_confirmada(monkeypatch, tmp_path, arquivos, esperado):
    _todas_as_ordens(monkeypatch, tmp_path, arquivos, esperado)


def test_motivo_de_preco_sem_data_na_lista(monkeypatch, tmp_path):
    _agrega(monkeypatch, tmp_path, [_l(V, 60.0)], [_l(V, 70.0)])
    ws = load_workbook(tmp_path / "full.xlsx")["A conferir"]
    col = [c.value for c in ws[1]].index("A conferir")
    assert all(r[col].startswith(SEM_ORDEM) for r in ws.iter_rows(min_row=2, values_only=True))


def test_so_de_regua_com_a_maior_margem_fora_do_top(tmp_path):
    from myp_arbitrage_scanner import generate_xlsx
    cards = [_linha(V, name="Passa", margin_pct=0.55), _linha(V, name="Regua", margin_pct=0.60)]
    out = tmp_path / "x.xlsx"
    generate_xlsx(cards, str(out), threshold=0.70)        # corte acima das duas
    wb = load_workbook(out)
    assert wb["🔥 Deals"].max_row == wb["🏆 Top 50 Margin"].max_row == 1
    ws = wb["All EN Cards"]
    h = [c.value for c in ws[1]]
    for r in ws.iter_rows(min_row=2, values_only=True):
        assert r[h.index("Régua")] == "margem abaixo do corte de 70%" and not r[h.index("A conferir")]
        assert r[h.index("Margem venda %")] is not None
    resumo = dict(r[:2] for r in wb["Summary"].iter_rows(values_only=True))
    assert resumo["Deals Found (clean)"] == 0
