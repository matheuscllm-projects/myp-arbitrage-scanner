"""r9: palavra que sobra = a conferir, regra por linha na planilha, paginação por acabamento no DBZ e One Piece,
código normalizado, ofertas sem referência, empate de preço, revalidação e corte. Preços inventados, offline."""
import logging

import pytest
from bs4 import BeautifulSoup
from openpyxl import Workbook, load_workbook

import finish_rule as F
import myp_arbitrage_scanner as m
from test_r7_2026_12_24 import NM, _indice, _scraper
from myp_arbitrage_scanner import MYPScraper
from test_revisao_2026_12_22 import BASE, SSP, _card, _pages
from test_v5_8_offline import _marketplace_container, _seller_row, _variant_page, _variants_session


def _motivos(titulo, produto, subs=("Normal",), **kw):
    return F.check([""], titulo, produto, set(subs), dict.fromkeys(subs, 10.0), **kw)[1]


@pytest.mark.parametrize("titulo,sub", [("Goku (Nonfoil)", "Foil"), ("Goku (Full Art)", "Normal")])
def test_nonfoil_e_full_art_no_titulo_vao_a_conferir(titulo, sub):
    assert _motivos(titulo, "Goku", (sub,), by_name=True)


def test_master_ball_fora_de_parenteses_no_produto_vai_a_conferir():
    assert _motivos("Pikachu (1/100)", "Pikachu Master Ball Pattern", neutral="1/100", unique=True)


@pytest.mark.parametrize("palavra", ["Galaxy", "Cosmos", "Crosshatch", "Qualquer"])
def test_palavra_fora_de_qualquer_lista_vai_a_conferir(palavra):
    assert _motivos(f"Pikachu {palavra} (1/100)", "Pikachu", neutral="1/100")
    assert not _motivos("Pikachu (1/100)", "Pikachu - 001/100", neutral="1/100")


def test_codigo_normalizado_acha_a_irma():
    base = {"name": "Goku", "number": "FB1-1", "code": "FB1-1", "cat": 1, "group_id": 1, "prices": {"Normal": 3.0},
            "subs": {"Normal"}}
    cara = dict(base, name="Goku (Parallel)", number="FB01-001", prices={"Normal": 30.0})
    doubts = F.check_entry([""], "Goku (Parallel)", cara, ({"by_group": {1: [base, cara]}},))[1]
    assert F.VERSION_DEARER in doubts


@pytest.mark.parametrize("valor", ["r8", None])
def test_planilha_com_linha_de_outra_regra_e_recusada(tmp_path, valor):
    import myp_summary
    path = tmp_path / "a.xlsx"
    m.generate_xlsx([_card()], str(path), 0.30)
    wb = load_workbook(path)
    ws = wb["All EN Cards"]
    ws.cell(2, [c.value for c in ws[1]].index(F.RULE_COLUMN) + 1).value = valor
    wb.save(path)
    with pytest.raises(ValueError, match="refaça o scan"):
        myp_summary.build_markdown(str(path), str(tmp_path / "s.md"), "daily")


def _linhas(monkeypatch, jogo, produtos, pagina1, pagina2=None, lojistas=()):
    """Scrape de verdade de uma página de marketplace; `pagina2` None = não há segunda página."""
    idx = _indice(monkeypatch, jogo, produtos)
    codigo = "FB01-001" if jogo == "dbz" else "OP01-025"
    linhas = "".join(_seller_row(lang, NM, preco, foil=rotulo) for lang, preco, rotulo in pagina1)
    loja = "".join(_seller_row(lang, NM, preco, foil=rotulo) for lang, preco, rotulo in lojistas)
    loja = f'<table class="table-striped table-bordered">{loja}</table>' if loja else ""
    pag = '<ul class="pagination"><a href="?estoque-outros-page=2">2</a></ul>' if pagina2 is not None else ""
    sc = _scraper(jogo)
    ed = {"title": "Set", "section": "dbsfusion" if jogo == "dbz" else "onepiece"}
    if jogo == "dbz":
        sc.indices = {cat: idx for _s, cat in sc.sections}
    else:
        sc.op_index = idx
    html = f"<html><body><h1>Goku ({codigo})</h1>{loja}{_marketplace_container(linhas, pag)}</body></html>"
    monkeypatch.setattr(sc, "_get", lambda url, save_debug=False: BeautifulSoup(html, "lxml"))
    monkeypatch.setattr(sc, "_get_seller_page", lambda url, pg: None)
    if jogo == "dbz":
        carta = sc.scrape_dbz_product("u", ed, sc.sections[0][1], 1, 50.0)
        return sc, carta, [carta, *sc.extra_rows]
    carta = sc.scrape_op_product("u", ed, 1, 50.0)
    return sc, carta, [carta, *sc.extra_rows]


@pytest.mark.parametrize("jogo", ["dbz", "op"])
def test_acabamento_mais_caro_que_a_pagina_1_fica_com_paginacao_incompleta(monkeypatch, jogo):
    mercado = [("Inglês", "60,00", "Mirror"), ("Português", "80,00", "Normal")]
    _sc, _c, rows = _linhas(monkeypatch, jogo, [("Goku", {"Normal": 3.0})], mercado, pagina2=[],
                            lojistas=[("Inglês", "100,00", "Normal")])
    por_preco = {r.myp_lowest_en_nm: r.en_truncation_risk for r in rows}
    assert por_preco == {60.0: False, 100.0: True}


@pytest.mark.parametrize("jogo", ["dbz", "op"])
def test_sem_referencia_nao_perde_as_outras_ofertas(monkeypatch, jogo):
    sc, carta, _rows = _linhas(monkeypatch, jogo, [("Goku", {"Normal": None})],
                               [("Inglês", "90,00", "Mirror"), ("Inglês", "100,00", "Normal")])
    assert sorted([carta.myp_lowest_en_nm, *(r.myp_lowest_en_nm for r in sc.semref[-1:])]) == [90.0, 100.0]


def test_empate_de_preco_nao_descarta_a_oferta_em_duvida(monkeypatch):
    monkeypatch.setattr(m, "fetch_usd_brl", lambda s: 5.0)
    sc = MYPScraper(delay=0.0, tcg_source="tcgcsv")
    sc.session = _variants_session({"groups": [{"groupId": 1, "name": "EX", "abbreviation": "SSP"}], "sets": {"1": {
        "products": [{"productId": 7, "name": "Gengar", "extendedData": [{"name": "Number", "value": "010/191"}]}],
        "prices": [{"productId": 7, "marketPrice": 40.0, "midPrice": 40.0, "subTypeName": "Normal"}]}}})
    sc.fx_usd_brl = 5.0
    sc.get_all_editions = lambda: [{"title": SSP[1], "url": "ed"}]
    sc.get_edition_products = lambda url: [BASE]
    _pages(sc, {BASE: _variant_page("Gengar (010/191)", "200,00", [("55,00", "Normal"), ("55,00", "Foil")])})
    cards = sc.scan()
    assert any(c.myp_finish == "Foil" and c.match_status == "REVIEW" for c in cards), [(c.myp_finish, c.match_status) for c in cards]


def test_revalidacao_grava_o_motivo_em_all_en_cards(monkeypatch, tmp_path):
    from scripts import revalidate_deals as R
    monkeypatch.setattr(R, "MYPScraper", lambda *a, **k: None)
    monkeypatch.setattr(R, "revalidate_url", lambda s, u: {"error": "HTTP 500"})
    monkeypatch.setattr(R.time, "sleep", lambda s: None)
    path = tmp_path / "a.xlsx"
    m.generate_xlsx([_card()], str(path), 0.30)
    R.revalidate(path, tmp_path / "b.xlsx")
    ws = load_workbook(tmp_path / "b.xlsx")["All EN Cards"]
    linha = dict(zip([c.value for c in ws[1]], [c.value for c in ws[2]]))
    assert "página não abriu" in (linha["A conferir"] or "")


def test_revalidacao_sem_nenhuma_linha_processada_falha_mesmo_com_herdadas(monkeypatch, tmp_path):
    from scripts import revalidate_deals as R
    monkeypatch.setattr(R, "MYPScraper", lambda *a, **k: None)
    wb = Workbook()
    wb.active.title = "🔥 Deals"
    wb.active.append(["Card Name", "URL", F.RULE_COLUMN])
    wb.active.append([None, "u", F.RULE])
    ws = wb.create_sheet("A conferir")
    ws.append(["Card Name", "URL", F.RULE_COLUMN, "A conferir"])
    ws.append(["Goku", "u", F.RULE, "motivo"])
    wb.save(tmp_path / "a.xlsx")
    with pytest.raises(SystemExit):
        R.revalidate(tmp_path / "a.xlsx", tmp_path / "b.xlsx")


def test_regua_mostra_o_corte_com_decimais(tmp_path):
    path = tmp_path / "a.xlsx"
    m.generate_xlsx([_card(margin_pct=0.322)], str(path), 0.325)
    ws = load_workbook(path)["All EN Cards"]
    linha = dict(zip([c.value for c in ws[1]], [c.value for c in ws[2]]))
    assert linha["Régua"] == "margem abaixo do corte de 32.5%"


def _pokemon_nome(pt, en, produto):
    sc = MYPScraper.__new__(MYPScraper)
    sc._cid_for = lambda *a: "x-1"
    sc._tcgcsv_candidates = {"x-1": [{"product_id": 1, "name": produto, "name_norm": m.normalize_card_name(produto),
                                      "number": "25/198", "den": 198, "prices": {"Normal": 10.0}, "mid_subs": set(), "lows": {}}]}
    return sc._tcgcsv_quote(f"{pt} (025/198)", "Set", [""], alt_names=[en])["status"]


@pytest.mark.parametrize("extra", ["Championship", "Xyzzy", "Gold Star"])
@pytest.mark.parametrize("alt", ["Pikachu", ""])
def test_palavra_do_nome_em_portugues_nao_some(extra, alt):
    assert _pokemon_nome(f"Pikachu {extra}", alt, "Pikachu") == "REVIEW"


def test_treinador_traduzido_limpo_continua_limpo_e_com_staff_nao():
    assert _pokemon_nome("Pesquisa de Professores", "Professor's Research", "Professor's Research") == "VERIFIED"
    assert _pokemon_nome("Pesquisa de Professores Staff", "Professor's Research", "Professor's Research") == "REVIEW"


@pytest.mark.parametrize("jogo", ["dbz", "op"])
def test_nome_bilingue_de_dbz_e_op_nao_perde_o_portugues(monkeypatch, jogo):
    idx = _indice(monkeypatch, jogo, [("Goku", {"Normal": 3.0})])
    codigo = "FB01-001" if jogo == "dbz" else "OP01-025"
    sc = _scraper(jogo)
    html = (f'<html><body><h1>Goku Championship ({codigo})Goku</h1><table class="table-striped table-bordered">'
            f'{_seller_row("Inglês", NM, "100,00", foil="Normal")}</table></body></html>')
    monkeypatch.setattr(sc, "_get", lambda url, save_debug=False: BeautifulSoup(html, "lxml"))
    ed = {"title": "Set", "section": "dbsfusion" if jogo == "dbz" else "onepiece"}
    if jogo == "dbz":
        sc.indices = {cat: idx for _s, cat in sc.sections}
        carta = sc.scrape_dbz_product("u", ed, sc.sections[0][1], 1, 50.0)
    else:
        sc.op_index = idx
        carta = sc.scrape_op_product("u", ed, 1, 50.0)
    assert "championship" in carta.finish_doubt
