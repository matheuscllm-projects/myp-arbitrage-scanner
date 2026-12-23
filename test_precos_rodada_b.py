"""Erros de preço confirmados em 2026-12-23 (offline, sem rede)."""
import sys

import pytest

import myp_aggregate
from myp_aggregate import load_chunk_cards
from myp_arbitrage_scanner import MAX_SELLER_PAGES, generate_xlsx
from test_revisao_2026_12_22 import (
    BASE, NM, SSP, _card, _duas_versoes, _marketplace_container, _pages, _seller_row)

V, R = "VERIFIED", "REVIEW"


# ── aggregate: a mesma carta em chunks sobrepostos ───────────────────────
def _linha(status, preco=60.0, **kw):
    return _card(**{**dict(match_status=status, match_reason="motivo", tcg_product_id=7,
                           tcg_product_name="Pikachu", tcg_finish="Normal",
                           myp_lowest_en_nm=preco), **kw})


def _agrega(monkeypatch, tmp_path, *chunks):
    argv = ["agg"]
    for i, cards in enumerate(chunks):
        path = tmp_path / f"c{i}.xlsx"
        generate_xlsx(cards, str(path), 0.30)
        argv.append(str(path))
    full = tmp_path / "full.xlsx"
    monkeypatch.setattr(sys, "argv", argv + ["-o", str(full)])
    assert myp_aggregate.main() == 0
    return sorted((c.match_status, c.myp_lowest_en_nm) for c in load_chunk_cards(full))


@pytest.mark.parametrize("outro", [R, ""])
def test_aggregate_prefere_verified_que_veio_depois(monkeypatch, tmp_path, outro):
    got = _agrega(monkeypatch, tmp_path, [_linha(outro, 60.0)], [_linha(V, 70.0)])
    assert got == [(V, 70.0)]


def test_aggregate_nao_perde_verified_do_mesmo_chunk(monkeypatch, tmp_path):
    """A página tem oferta sem versão confirmada a R$60 e a Normal a R$70: o scan
    direto mostra as duas, e o consolidado também tem de mostrar."""
    chunk = [_linha(R, 60.0), _linha(V, 70.0)]
    assert _agrega(monkeypatch, tmp_path, chunk) == [(R, 60.0), (V, 70.0)]
    assert _agrega(monkeypatch, tmp_path, [_linha(R, 65.0)], chunk) == [(R, 60.0), (V, 70.0)]


def test_aggregate_sem_status_ao_lado_da_verified_sai_a_conferir(monkeypatch, tmp_path):
    chunk = [_linha("", 60.0, match_reason=""), _linha(V, 70.0)]
    assert _agrega(monkeypatch, tmp_path, chunk) == [(R, 60.0), (V, 70.0)]
    rows = {c.match_status: c for c in load_chunk_cards(tmp_path / "full.xlsx")}
    assert "não confirmada" in rows[R].match_reason
    assert rows[V].match_reason == "motivo"


def test_aggregate_sem_status_sozinha_nao_muda(monkeypatch, tmp_path):
    assert _agrega(monkeypatch, tmp_path, [_linha("", 60.0)]) == [("", 60.0)]


@pytest.mark.parametrize("inverte", [False, True])
def test_aggregate_ordem_dos_chunks_nao_apaga_oferta_a_conferir(monkeypatch, tmp_path, inverte):
    chunks = [[_linha(V, 70.0)], [_linha(R, 60.0), _linha(V, 70.0)]]
    got = _agrega(monkeypatch, tmp_path, *(chunks[::-1] if inverte else chunks))
    assert got == [(R, 60.0), (V, 70.0)]


@pytest.mark.parametrize("a,b", [(V, R), (V, V), (R, R), ("", R)])
def test_aggregate_sem_verified_melhor_mantem_o_primeiro(monkeypatch, tmp_path, a, b):
    assert _agrega(monkeypatch, tmp_path, [_linha(a, 60.0)], [_linha(b, 70.0)]) == [(a, 60.0)]


def test_aggregate_nao_mistura_versoes_diferentes(monkeypatch, tmp_path):
    got = _agrega(monkeypatch, tmp_path, [_linha(R, 60.0)],
                  [_linha(V, 70.0, tcg_finish="Reverse Holofoil")])
    assert got == [(R, 60.0), (V, 70.0)]


# ── outro acabamento: lista de ofertas em inglês cortada ─────────────────
def _pagina_cheia(normal, ultima_pagina):
    """Lojistas com Normal e Reverse em inglês; marketplace cheia de português."""
    lojistas = "".join(_seller_row("Inglês", NM, p, foil=f) for p, f in (
        (normal, "Normal"), ("100,00", "Reverse"), ("120,00", "Reverse")))
    mkt = "".join(_seller_row("Português", NM, f"{20 + i},00") for i in range(16))
    pag = f'<a href="?estoque-outros-page={ultima_pagina}">{ultima_pagina}</a>'
    return ('<html><body><h1>Gengar (010/191)</h1><span class="estat-tcg">R$ 50,00</span>'
            f'<table class="table-striped table-bordered"><tbody>{lojistas}</tbody></table>'
            f'{_marketplace_container(mkt, pag)}</body></html>')


def _reverse(normal, ultima_pagina, lidas):
    sc = _duas_versoes([])
    assert sc._prefill_tcgcsv_set(*SSP)
    page = f"<html><body>{_marketplace_container(_seller_row('Português', NM, '130,00'))}</body></html>"
    _pages(sc, {BASE: _pagina_cheia(normal, ultima_pagina),
                **{f"{BASE}?estoque-outros-page={n}": page for n in lidas}})
    card = sc.scrape_product(BASE, SSP[1])
    rev, = [c for c in sc._finish_deals if c.tcg_finish == "Reverse Holofoil"]
    assert (rev.myp_lowest_en_nm, rev.tcg_player_price, rev.match_status) == (100.0, 300.0, V)
    return sc, card, rev


# Normal acima do piso: há linha principal; abaixo: só a de outro acabamento.
PISO = pytest.mark.parametrize("normal,tem_principal", [("55,00", True), ("45,00", False)])


@PISO
@pytest.mark.parametrize("ultima,lidas", [
    (2, []),                                                       # página 2 não abriu
    (MAX_SELLER_PAGES + 1, range(2, MAX_SELLER_PAGES + 1)),         # passou do limite
])
def test_outro_acabamento_avisa_lista_cortada(normal, tem_principal, ultima, lidas):
    sc, card, rev = _reverse(normal, ultima, lidas)
    assert (card is not None) is tem_principal
    assert rev.en_truncation_risk is True
    assert sc._stats["en_truncation_risks"] == 1 + tem_principal


@PISO
def test_outro_acabamento_com_lista_inteira_segue_sem_aviso(normal, tem_principal):
    sc, card, rev = _reverse(normal, 2, [2])
    assert (card is not None) is tem_principal
    assert rev.en_truncation_risk is False
    assert sc._stats["en_truncation_risks"] == 0


def _nao_pagina(normal, reverse, extra="", paginas=2):
    """Marketplace vai até R$80: acima da Normal, então as páginas 2+ não são lidas."""
    lojistas = "".join(_seller_row("Inglês", NM, p, foil=f) for p, f in (
        (normal, "Normal"), (reverse, "Reverse")))
    mkt = extra + "".join(_seller_row("Português", NM, f"{20 + 4 * i},00") for i in range(16))
    pag = f'<a href="?estoque-outros-page={paginas}">{paginas}</a>' if paginas > 1 else ""
    sc = _duas_versoes([])
    assert sc._prefill_tcgcsv_set(*SSP)
    _pages(sc, {BASE: (
        '<html><body><h1>Gengar (010/191)</h1><span class="estat-tcg">R$ 50,00</span>'
        f'<table class="table-striped table-bordered"><tbody>{lojistas}</tbody></table>'
        f'{_marketplace_container(mkt, pag)}</body></html>')})
    card = sc.scrape_product(BASE, SSP[1])
    assert sc._stats["seller_pages_followed"] == sc._stats["seller_page_fetch_failures"] == 0
    rev, = [c for c in sc._finish_deals if c.tcg_finish == "Reverse Holofoil"]
    return sc, card, rev


@PISO
@pytest.mark.parametrize("extra", ["", _seller_row("Inglês", NM, "58,00", foil="Normal")])
def test_outro_acabamento_mais_caro_que_a_pagina_lida_avisa(normal, tem_principal, extra):
    """Pode haver Reverse entre R$80 e R$180 nas páginas não lidas."""
    sc, card, rev = _nao_pagina(normal, "180,00", extra)
    assert (card is not None) is tem_principal
    assert (rev.myp_lowest_en_nm, round(rev.margin_pct, 4)) == (180.0, 0.4)
    assert rev.en_truncation_risk is True and rev.single_en_seller_risk is True
    assert card is None or card.en_truncation_risk is False
    assert sc._stats["en_truncation_risks"] == 1


@PISO
@pytest.mark.parametrize("reverse,extra,paginas,preco", [
    ("75,00", "", 2, 75.0),                                              # já é o menor
    ("180,00", _seller_row("Inglês", NM, "70,00", foil="Reverse"), 2, 70.0),
    ("180,00", "", 1, 180.0),                                            # página única
])
def test_outro_acabamento_sem_oferta_menor_possivel_nao_avisa(
        normal, tem_principal, reverse, extra, paginas, preco):
    sc, card, rev = _nao_pagina(normal, reverse, extra, paginas)
    assert (card is not None) is tem_principal
    assert (rev.myp_lowest_en_nm, rev.en_truncation_risk) == (preco, False)
    assert sc._stats["en_truncation_risks"] == 0
