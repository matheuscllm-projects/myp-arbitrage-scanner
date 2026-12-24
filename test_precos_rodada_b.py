"""Erros de preço confirmados em 2026-12-23 (offline, sem rede)."""
import importlib.util
import sys
from pathlib import Path

import pytest
from openpyxl import load_workbook

import myp_aggregate
from myp_aggregate import load_chunk_cards
from myp_arbitrage_scanner import generate_xlsx
from test_revisao_2026_12_22 import (
    BASE, NM, SSP, _card, _duas_versoes, _marketplace_container, _page1_only_pt, _pages,
    _seller_row, _summary, _wants_index)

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
def test_aggregate_verified_que_veio_depois_nao_apaga_a_outra(monkeypatch, tmp_path, outro):
    """Preço diferente sem "Updated": as duas ficam, a conferir (parecer da r4)."""
    got = _agrega(monkeypatch, tmp_path, [_linha(outro, 60.0)], [_linha(V, 70.0)])
    assert got == [(R, 60.0), (R, 70.0)]


def test_aggregate_nao_perde_verified_do_mesmo_chunk(monkeypatch, tmp_path):
    """A página tem oferta sem versão confirmada a R$60 e a Normal a R$70: o scan
    direto mostra as duas, e o consolidado também tem de mostrar."""
    chunk = [_linha(R, 60.0), _linha(V, 70.0)]
    assert _agrega(monkeypatch, tmp_path, chunk) == [(R, 60.0), (V, 70.0)]
    assert _agrega(monkeypatch, tmp_path, [_linha(R, 65.0)], chunk) == [(R, 60.0), (R, 65.0), (R, 70.0)]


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
    assert got == [(R, 60.0), (R, 70.0)]


@pytest.mark.parametrize("a,b", [(V, V), (R, R), ("", R)])
def test_aggregate_preco_diferente_sem_updated_nao_sai_limpo(monkeypatch, tmp_path, a, b):
    assert _agrega(monkeypatch, tmp_path, [_linha(a, 60.0)], [_linha(b, 70.0)]) == [(R, 60.0), (R, 70.0)]


def test_aggregate_nao_mistura_versoes_diferentes(monkeypatch, tmp_path):
    got = _agrega(monkeypatch, tmp_path, [_linha(R, 60.0)],
                  [_linha(V, 70.0, tcg_finish="Reverse Holofoil")])
    assert got == [(R, 60.0), (R, 70.0)]   # mesma página, acabamentos diferentes entre arquivos: a conferir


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


def _url(n):
    return f"{BASE}?estoque-outros-page={n}"


def _reverse(normal, ultima_pagina, lidas, ruins=None):
    """`lidas`: páginas boas; `ruins`: {página: html ilegível}; as demais não abrem."""
    sc = _duas_versoes([])
    assert sc._prefill_tcgcsv_set(*SSP)
    page = f"<html><body>{_marketplace_container(_seller_row('Português', NM, '130,00'))}</body></html>"
    fetched = _pages(sc, {BASE: _pagina_cheia(normal, ultima_pagina),
                          **{_url(n): page for n in lidas},
                          **{_url(n): html for n, html in (ruins or {}).items()}})
    card = sc.scrape_product(BASE, SSP[1])
    rev, = [c for c in sc._finish_deals if c.tcg_finish == "Reverse Holofoil"]
    # EN-NM com "R$ --" na página: a linha sai a conferir
    esperado = R if SEM_PRECO in (ruins or {}).values() else V
    assert (rev.myp_lowest_en_nm, rev.tcg_player_price, rev.match_status) == (100.0, 300.0, esperado)
    return sc, card, rev, fetched


# Normal acima do piso: há linha principal; abaixo: só a de outro acabamento.
PISO = pytest.mark.parametrize("normal,tem_principal", [("55,00", True), ("45,00", False)])


@PISO
@pytest.mark.parametrize("ultima,lidas,buscadas,falhas", [
    (2, [], [2], 1),                                               # página 2 não abriu
    (11, range(2, 12), [2, 3, 4, 5, 6, 7, 8, 9, 10], 0),            # passou do limite
])
def test_outro_acabamento_avisa_lista_cortada(
        normal, tem_principal, ultima, lidas, buscadas, falhas):
    sc, card, rev, fetched = _reverse(normal, ultima, lidas)
    assert fetched == [BASE] + [_url(n) for n in buscadas]
    assert sc._stats["seller_page_fetch_failures"] == falhas
    assert (card is not None) is tem_principal
    assert rev.en_truncation_risk is True
    assert sc._stats["en_truncation_risks"] == 1 + tem_principal


@PISO
def test_outro_acabamento_com_lista_inteira_segue_sem_aviso(normal, tem_principal):
    sc, card, rev, fetched = _reverse(normal, 2, [2])
    assert fetched == [BASE, _url(2)]
    assert (card is not None) is tem_principal
    assert rev.en_truncation_risk is False
    assert sc._stats["en_truncation_risks"] == 0


# página que abre, mas sem lista legível: não conta como lida
SEM_BLOCO = "<html><body><p>sem lista</p></body></html>"
BLOCO_VAZIO = f"<html><body>{_marketplace_container('')}</body></html>"
SEM_PRECO = f"<html><body>{_marketplace_container(_seller_row('Inglês', NM, '--'))}</body></html>"
ILEGIVEL = pytest.mark.parametrize("html", [SEM_BLOCO, BLOCO_VAZIO, SEM_PRECO])


@PISO
@ILEGIVEL
@pytest.mark.parametrize("ultima", [2, 3])
def test_ultima_pagina_sem_lista_legivel_avisa(normal, tem_principal, html, ultima):
    sc, card, rev, fetched = _reverse(normal, ultima, range(2, ultima), {ultima: html})
    assert fetched == [BASE] + [_url(n) for n in range(2, ultima + 1)]
    assert (card is not None) is tem_principal
    assert rev.en_truncation_risk is True
    assert card is None or card.en_truncation_risk is True
    assert sc._stats["seller_pages_followed"] == ultima - 2
    assert sc._stats["seller_page_fetch_failures"] == 0


def _dbz_op(monkeypatch, scanner, pagina2, pagina3=None):
    import myp_dbz_scanner as d
    import myp_op_scanner as o
    entry = {"name": "Goku", "prices": {"Normal": 100.0}, "lows": {}, "url": "u",
             "rarity": "R", "pid": 1}
    mod, cls, ref, fn, ed = {
        "dbz": (d, d.MYPDbzScraper, "find_reference", "scrape_dbz_product", "dbsfusion"),
        "op": (o, o.MYPOpScraper, "find_reference_op", "scrape_op_product", "onepiece"),
    }[scanner]
    monkeypatch.setattr(mod, ref, lambda *a, **k: (entry, "codigo"))
    sc = cls(delay=0.0)
    sc.op_index = {}
    page1 = _page1_only_pt("0,00").replace(
        '<div id="lista', '<table class="table-striped table-bordered"><tbody>'
        + _seller_row("Inglês", NM, "200,00") + '</tbody></table><div id="lista', 1)
    if pagina3:
        page1 = page1.replace("estoque-outros-page=2", "estoque-outros-page=3")
    fetched = _pages(sc, {BASE: page1, _url(2): pagina2, **({_url(3): pagina3} if pagina3 else {})})
    args = [BASE, {"title": "E", "section": ed}, None]
    args += [{}, 5.0] if ed == "dbsfusion" and _wants_index(sc, fn) else [5.0]
    card = getattr(sc, fn)(*args)
    assert fetched == [BASE, _url(2)] + [_url(3)] * bool(pagina3)
    assert pagina3 or card.myp_lowest_en_nm == 200.0
    return card


@ILEGIVEL
@pytest.mark.parametrize("scanner", ["dbz", "op"])
def test_dbz_e_op_avisam_ultima_pagina_sem_lista(monkeypatch, scanner, html):
    assert _dbz_op(monkeypatch, scanner, html).en_truncation_risk is True


@pytest.mark.parametrize("scanner", ["dbz", "op"])
def test_dbz_e_op_com_ultima_pagina_lida_seguem_sem_aviso(monkeypatch, scanner):
    boa = f"<html><body>{_marketplace_container(_seller_row('Português', NM, '230,00'))}</body></html>"
    assert _dbz_op(monkeypatch, scanner, boa).en_truncation_risk is False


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


# ── oferta a conferir nunca aparece como boa em aba ou resumo ────────────
def _resumo(path):
    rows = [r[:2] for r in load_workbook(path)["Summary"].iter_rows(values_only=True)]
    top = [i for i, r in enumerate(rows) if r[0] == "Top 10 Deals:"][0]
    return dict(r for r in rows[:top] if r[0]), [r[0] for r in rows[top + 1:] if r[0]]


def _verde(cell):
    return cell.fill.fill_type == "solid" and cell.fill.fgColor.rgb.endswith("C6EFCE")


def test_consolidado_tira_oferta_a_conferir_do_top_10(monkeypatch, tmp_path):
    ok = dict(name="Confirmada", margin_pct=0.40)
    outra = _linha("", 60.0, match_reason="", name="Sem versão", margin_pct=0.45)
    _agrega(monkeypatch, tmp_path, [_linha(V, 70.0, **ok), outra], [_linha(V, 70.0, **ok), outra])
    full = tmp_path / "full.xlsx"
    dados, top10 = _resumo(full)
    assert top10 == ["Confirmada"]
    assert (dados["Deals Found (clean)"], dados["A conferir"]) == (1, 1)
    # a oferta não some: segue nas abas de linhas, com o motivo
    for aba in ("A conferir", "All EN Cards"):
        rows = list(load_workbook(full)[aba].iter_rows(values_only=True))
        col = {h: i for i, h in enumerate(rows[0])}
        linha, = [r for r in rows[1:] if r[col["Card Name"]] == "Sem versão"]
        assert linha[col["Match Status"]] == R and linha[col["Match Reason"]]
    md = _summary(full, tmp_path)
    assert "**Deals (≥30%):** 1 | **Limpos (preço real):** 1 |" in md


@pytest.mark.parametrize("status", [V])
def test_top_10_mantem_confirmada(tmp_path, status):
    path = tmp_path / "x.xlsx"
    generate_xlsx([_linha(status, margin_pct=0.55)], str(path), 0.30)
    dados, top10 = _resumo(path)
    assert len(top10) == 1 and dados["Deals Found (clean)"] == 1
    assert _verde(load_workbook(path)["🔥 Deals"].cell(row=2, column=1))


def test_nome_da_oferta_a_conferir_nao_fica_verde(tmp_path):
    path = tmp_path / "x.xlsx"
    generate_xlsx([_linha(R, margin_pct=0.55)], str(path), 0.30)
    assert not any(_verde(load_workbook(path)["🔥 Deals"].cell(row=2, column=c))
                   for c in (1, 2, 3))


@pytest.mark.parametrize("sinal", [{"flag_lixo": True}, {"flag_ref_volatil": True}])
def test_contagem_de_limpos_nao_inclui_preco_a_validar(tmp_path, sinal):
    path = tmp_path / "x.xlsx"
    generate_xlsx([_linha(V, margin_pct=0.40), _linha(V, margin_pct=0.45, **sinal)],
                  str(path), 0.30)
    dados, top10 = _resumo(path)
    assert (dados["Deals Found (clean)"], len(top10)) == (1, 1)


def test_revalidate_separa_oferta_a_conferir_e_pagina_que_nao_abriu(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location(
        "revalidate_deals", Path(__file__).parent / "scripts" / "revalidate_deals.py")
    rd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rd)
    monkeypatch.setattr(rd, "revalidate_url", lambda sc, url: (
        {"error": "HTTP 503"} if url.endswith("/caiu") else {"suspect": False, "ratio": 1.0}))
    src, out = tmp_path / "in.xlsx", tmp_path / "out.xlsx"
    generate_xlsx([_linha(V, name="Boa", margin_pct=0.40),
                   _linha(R, name="Conferir", margin_pct=0.40),
                   _linha(V, name="Caiu", margin_pct=0.40, product_url="https://x/caiu")],
                  str(src), 0.30)
    rd.revalidate(src, out, delay=0)
    wb = load_workbook(out)
    nomes = {n: [r[0] for r in wb[n].iter_rows(min_row=2, values_only=True)]
             for n in wb.sheetnames}
    assert nomes["🔥 Deals Limpos"] == ["Boa"]
    assert sorted(nomes["🔎 A conferir"]) == ["Caiu", "Conferir"]
    resumo = dict(wb["Summary"].iter_rows(values_only=True))
    assert (resumo["Deals limpos"], resumo["Deals a conferir"]) == (1, 2)
    for aba in ("🔎 A conferir", "All EN Cards"):
        cab, *linhas = wb[aba].iter_rows(values_only=True)
        for r in linhas:
            if r[0] in ("Conferir", "Caiu"):
                assert r[cab.index("Margem venda %")] is None and r[cab.index("Diff (R$)")] is None, (aba, r)


# ── página do meio sem preço: as seguintes ainda são lidas (2026-12-24) ──
@pytest.mark.parametrize("vazia", [BLOCO_VAZIO, SEM_PRECO])
def test_pagina_do_meio_sem_preco_nao_esconde_a_reverse_da_seguinte(vazia):
    sc = _duas_versoes([])
    assert sc._prefill_tcgcsv_set(*SSP)
    p1 = _pagina_cheia("45,00", 3)
    for p in ("100,00", "120,00"):                      # página 1 só com a Normal em inglês
        p1 = p1.replace(_seller_row("Inglês", NM, p, foil="Reverse"), "")
    p3 = f"<html><body>{_marketplace_container(_seller_row('Inglês', NM, '180,00', foil='Reverse'))}</body></html>"
    fetched = _pages(sc, {BASE: p1, _url(2): vazia, _url(3): p3})
    assert sc.scrape_product(BASE, SSP[1]) is None      # a Normal está abaixo do piso
    assert fetched == [BASE, _url(2), _url(3)]
    rev, = [c for c in sc._finish_deals if c.tcg_finish == "Reverse Holofoil"]
    assert (rev.myp_lowest_en_nm, rev.tcg_player_price) == (180.0, 300.0)
    assert rev.en_truncation_risk is True               # a página 2 segue não lida


@pytest.mark.parametrize("scanner", ["dbz", "op"])
def test_dbz_e_op_leem_a_pagina_depois_da_vazia(monkeypatch, scanner):
    p3 = f"<html><body>{_marketplace_container(_seller_row('Inglês', NM, '150,00'))}</body></html>"
    card = _dbz_op(monkeypatch, scanner, BLOCO_VAZIO, p3)
    assert (card.myp_lowest_en_nm, card.en_truncation_risk) == (150.0, True)
