"""P1 antigos do MYP (missão 2412): oferta em inglês sem preço e linha sem identidade no consolidado. Offline."""
import pytest

import myp_dbz_summary
import myp_op_summary
from margin import COL_MARGEM
from test_precos_rodada_b import (
    PISO, V, R, _agrega, _dbz_op, _linha, _pagina_cheia, _url, load_chunk_cards)
from test_revisao_2026_12_22 import (
    BASE, NM, SSP, _duas_versoes, _marketplace_container, _pages, _seller_row, _summary)

PT = _seller_row("Português", NM, "130,00")
SEM_PRECO = _seller_row("Inglês", NM, "--")
SEM_CIFRAO = SEM_PRECO.replace("R$ --", "consulte")
NOTA = "sem preço legível"


def _scan(normal, pagina2):
    sc = _duas_versoes([])
    assert sc._prefill_tcgcsv_set(*SSP)
    _pages(sc, {BASE: _pagina_cheia(normal, 2),
                _url(2): f"<html><body>{_marketplace_container(pagina2)}</body></html>"})
    card = sc.scrape_product(BASE, SSP[1])
    return sc, ([card] if card else []) + sc._finish_deals


@PISO
@pytest.mark.parametrize("sem_preco", [SEM_PRECO, SEM_CIFRAO])
def test_portugues_legivel_nao_esconde_ingles_sem_preco(normal, tem_principal, sem_preco):
    assert "R$" not in SEM_CIFRAO
    sc, cards = _scan(normal, PT + sem_preco)
    assert len(cards) == 1 + tem_principal
    for c in cards:
        assert (c.match_status, c.en_truncation_risk) == (R, True)
        assert NOTA in c.match_reason
    assert any(NOTA in w for w in sc.coverage_warnings)


@pytest.mark.parametrize("linha", [
    _seller_row("Português", NM, "--"), _seller_row("Inglês", "SP - Pouco jogada", "--"),
    _seller_row("Inglês", NM, "--", foil="Jumbo"), ""])
def test_linha_que_nao_e_ingles_nm_nao_suja(linha):
    sc, cards = _scan("55,00", PT + linha)
    assert cards and all(not c.en_truncation_risk for c in cards)
    assert all(c.match_status == V or c.match_reason.startswith("Reverse mais cara") for c in cards)
    assert not any(NOTA in w for w in sc.coverage_warnings)


def _pagina_unica(*linhas):
    sc = _duas_versoes([])
    assert sc._prefill_tcgcsv_set(*SSP)
    _pages(sc, {BASE: ('<html><body><h1>Gengar (010/191)</h1><span class="estat-tcg">R$ 50,00</span>'
                       f'{_marketplace_container("".join(linhas))}</body></html>')})
    return sc, sc.scrape_product(BASE, SSP[1])


def test_na_pagina_1_sai_a_conferir_e_fora_dos_limpos(tmp_path):
    from myp_arbitrage_scanner import generate_xlsx
    sc, card = _pagina_unica(_seller_row("Inglês", NM, "70,00", foil="Reverse"),
                             _seller_row("Inglês", NM, "75,00", foil="Reverse"), PT, SEM_PRECO)
    assert card.match_status == R
    xlsx = tmp_path / "x.xlsx"
    generate_xlsx([card], str(xlsx), 0.30)
    md = _summary(xlsx, tmp_path)
    assert "Nenhum deal limpo" in md and NOTA in md


def test_so_ingles_sem_preco_avisa():
    sc, card = _pagina_unica(PT, SEM_PRECO)
    assert card is None
    assert any(NOTA in w for w in sc.coverage_warnings)


@pytest.mark.parametrize("scanner,summary", [("dbz", myp_dbz_summary), ("op", myp_op_summary)])
def test_dbz_e_op_marcam_revisar(monkeypatch, scanner, summary):
    pt = _seller_row("Português", NM, "230,00")
    html = f"<html><body>{_marketplace_container(pt + SEM_PRECO)}</body></html>"
    card = _dbz_op(monkeypatch, scanner, html)
    assert card.en_truncation_risk and card.en_unread
    assert any(NOTA in f for f in summary.row_flags({"⚠️ EN Trunc": "⚠️ SEM PREÇO"}))
    assert summary.row_flags({"⚠️ EN Trunc": "⚠️ MAYBE"}) == [
        "lista de vendedores lida pela metade: pode haver oferta mais barata"]


# --- consolidado ------------------------------------------------------------------
def _sem_id(preco=60.0, **kw):
    return _linha("", preco, tcg_product_id=None, tcg_finish="", tcg_product_name="",
                  match_reason="", **kw)


@pytest.mark.parametrize("chunks", [
    [[_sem_id()], [_linha(V, 70.0)]], [[_linha(V, 70.0)], [_sem_id()]], [[_sem_id(), _linha(V, 70.0)]]])
def test_linha_sem_identidade_ao_lado_da_confirmada_vai_a_conferir(monkeypatch, tmp_path, chunks):
    # em dois arquivos, a página foi lida com acabamentos diferentes: as duas saem (24/12)
    dois = len(chunks) == 2
    assert _agrega(monkeypatch, tmp_path, *chunks) == [(R, 60.0), (R if dois else V, 70.0)]
    rows = {c.myp_lowest_en_nm: c for c in load_chunk_cards(tmp_path / "full.xlsx")}
    assert ("acabamentos diferentes" if dois else "não confirmada") in rows[60.0].match_reason
    assert not rows[60.0].tcg_product_id and not rows[60.0].tcg_finish   # não herda o produto da outra


def test_linha_sem_identidade_de_outra_pagina_nao_muda(monkeypatch, tmp_path):
    got = _agrega(monkeypatch, tmp_path, [_sem_id(product_url="https://x/2")], [_linha(V, 70.0)])
    assert got == [("", 60.0), (V, 70.0)]


@pytest.mark.parametrize("a,b", [(R, V), ("", V), (V, R), (V, "")])
def test_oferta_a_conferir_nao_some_entre_arquivos(monkeypatch, tmp_path, a, b):
    """Sem "Updated" não há mais nova: as duas ficam, a conferir (parecer da r4)."""
    got = _agrega(monkeypatch, tmp_path, [_linha(a, 60.0)], [_linha(b, 70.0)])
    assert got == [(R, 60.0), (R, 70.0)]


# --- revisão do e15e647: identidade da oferta e uma só regra de "limpo" -----------
def test_duas_ofertas_a_conferir_do_mesmo_produto_ficam_as_duas_e_a_repetida_sai_uma(monkeypatch, tmp_path):
    altered = _linha(R, 60.0, myp_finish="Altered Art")
    normal = _linha(R, 70.0, myp_finish="Normal")
    esperado = [(R, 60.0), (R, 70.0)]
    assert _agrega(monkeypatch, tmp_path, [altered, normal]) == esperado
    assert _agrega(monkeypatch, tmp_path, [altered, normal], [altered, normal]) == esperado
    assert _agrega(monkeypatch, tmp_path, [altered], [normal]) == esperado


def test_oferta_principal_nao_sai_duas_vezes_com_preco_ilegivel():
    sc, cards = _scan(_seller_row("Inglês", NM, "170,00", foil="Reverse"),
                      _seller_row("Inglês", NM, "200,00") + SEM_PRECO)
    vistos = [(c.tcg_product_id, c.tcg_finish, c.myp_lowest_en_nm) for c in cards]
    assert vistos and len(vistos) == len(set(vistos)), vistos


def _conjunto():
    return [_linha(V, 70.0, product_url="https://x/limpo"),
            _linha(V, 71.0, product_url="https://x/reserva", tcg_source="myp_estat", tcg_real_usd=None),
            _linha(R, 72.0, product_url="https://x/conferir"),
            _linha(V, 73.0, product_url="https://x/lixo", flag_lixo=True),
            _linha(V, 74.0, product_url="https://x/um-vendedor", single_en_seller_risk=True, en_truncation_risk=True)]


def _totais(xlsx, tmp_path):
    from openpyxl import load_workbook
    ws = load_workbook(xlsx)["Summary"]
    planilha = next(r[1].value for r in ws.iter_rows() if r[0].value == "Deals Found (clean)")
    linhas = [r[0].value for r in ws.iter_rows(min_row=11)]
    md = _summary(xlsx, tmp_path)
    resumo = int(md.split("**Limpos (preço real):** ")[1].split()[0])
    return planilha, resumo, len([x for x in linhas if x])


def test_limpos_batem_entre_planilha_resumo_e_consolidado(monkeypatch, tmp_path):
    from myp_arbitrage_scanner import generate_xlsx
    direto = tmp_path / "direto.xlsx"
    generate_xlsx(_conjunto(), str(direto), 0.30)
    assert _totais(direto, tmp_path) == (1, 1, 1)
    _agrega(monkeypatch, tmp_path, _conjunto(), _conjunto())
    assert _totais(tmp_path / "full.xlsx", tmp_path) == (1, 1, 1)


@pytest.mark.parametrize("scanner", ["dbz", "op"])
def test_dbz_e_op_linha_sem_preco_nao_fica_verde(monkeypatch, tmp_path, scanner):
    from openpyxl import load_workbook
    import myp_dbz_scanner as d
    import myp_op_scanner as o
    html = f"<html><body>{_marketplace_container(_seller_row('Português', NM, '230,00') + SEM_PRECO)}</body></html>"
    card = _dbz_op(monkeypatch, scanner, html)
    card.margin_pct = 0.60
    gravar = d.generate_dbz_xlsx if scanner == "dbz" else o.generate_op_xlsx
    xlsx = tmp_path / "x.xlsx"
    gravar([card], [], str(xlsx), 0.30, 5.0)
    ws = load_workbook(xlsx).worksheets[0]
    col = [c.value for c in ws[1]].index(COL_MARGEM) + 1
    assert ws.cell(row=2, column=col).fill.fill_type is None
