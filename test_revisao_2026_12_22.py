"""Regressões da revisão de 2026-12-22 (offline, sem rede)."""
import json
import sys
import time

import pytest
from bs4 import BeautifulSoup

import myp_arbitrage_scanner as m
from myp_arbitrage_scanner import CardData, MYPScraper, generate_xlsx
from myp_summary import build_markdown
from test_v5_8_offline import (
    PRE, SSP, _marketplace_container, _seller_row, _variant_page, _variants_fixture,
    _variants_scraper, _variants_session)

NM = "NM - Quase nova"
BASE = "https://mypcards.com/pokemon/produto/1/carta"


def _pages(sc, pages):
    fetched = []

    def get(url, save_debug=False):
        fetched.append(url)
        return BeautifulSoup(pages[url], "lxml") if url in pages else None
    sc._get = get
    return fetched


def _page1_only_pt(tcg, first=100, step=2):
    rows = "".join(_seller_row("Português", NM, f"{first + i * step},00") for i in range(16))
    pag = '<ul class="pagination"><a href="?estoque-outros-page=2">2</a></ul>'
    return (f'<html><body><h1>Psyduck (053/198)</h1><span class="estat-tcg">R$ {tcg}</span>'
            f'{_marketplace_container(rows, pag)}</body></html>')


def _page2_en(price):
    row = _seller_row("Inglês", NM, price)
    return f"<html><body>{_marketplace_container(row)}</body></html>"


# ── página 1 lotada de PT/JP e NENHUM EN visível ─────────────────────────
def test_en_so_na_pagina_2_nao_e_descartado():
    sc = MYPScraper(delay=0.0)
    _pages(sc, {BASE: _page1_only_pt("557,40"),
                BASE + "?estoque-outros-page=2": _page2_en("200,00")})
    card = sc.scrape_product(BASE, "Edição sem mapa")
    assert card is not None, "EN-NM a R$200 na página 2 foi dado como 'sem vendedor EN'"
    assert card.myp_lowest_en_nm == 200.0


def test_sem_en_nao_pagina_quando_nenhum_preco_adiante_daria_deal():
    sc = MYPScraper(delay=0.0)
    # TCG 160 × 0,7 = R$112 de compra máxima; página 1 já chega a R$130.
    fetched = _pages(sc, {BASE: _page1_only_pt("160,00")})
    assert sc.scrape_product(BASE, "Edição sem mapa") is None
    assert fetched == [BASE]


def test_dbz_e_op_tambem_paginam_sem_en_na_pagina_1():
    from myp_dbz_scanner import MYPDbzScraper
    from myp_op_scanner import MYPOpScraper
    entry = {"name": "Goku", "prices": {"Normal": 100.0}, "lows": {}, "url": "u",
             "rarity": "R", "pid": 1}
    for cls, mod, fn, ed in (
            (MYPDbzScraper, "myp_dbz_scanner", "scrape_dbz_product", "dbsfusion"),
            (MYPOpScraper, "myp_op_scanner", "scrape_op_product", "onepiece")):
        import importlib
        mm = importlib.import_module(mod)
        name = "find_reference" if ed == "dbsfusion" else "find_reference_op"
        old = getattr(mm, name)
        setattr(mm, name, lambda *a, **k: (entry, "codigo"))
        try:
            sc = cls(delay=0.0)
            _pages(sc, {BASE: _page1_only_pt("0,00"),
                        BASE + "?estoque-outros-page=2": _page2_en("200,00")})
            sc.op_index = {}
            args = [BASE, {"title": "E", "section": ed}, None]
            args += [{}, 5.0] if ed == "dbsfusion" and _wants_index(sc, fn) else [5.0]
            card = getattr(sc, fn)(*args)
        finally:
            setattr(mm, name, old)
        assert card is not None and card.myp_lowest_en_nm == 200.0, cls.__name__


def _wants_index(sc, fn):
    import inspect
    return len(inspect.signature(getattr(sc, fn)).parameters) > 4


# ── coleta parcial nunca sai como scan inteiro ───────────────────────────
def _card(**kw):
    base = dict(name="Pikachu (058/102)", edition="E", product_url="https://x/1",
                myp_lowest_en_nm=60.0, tcg_player_price=120.0, tcg_real_usd=24.0,
                tcg_source="tcgcsv", match_status="VERIFIED", margin_pct=0.5, margin_brl=60.0, roi_pct=1.0,
                en_nm_sellers=3)
    return CardData(**{**base, **kw})


def _run_main(monkeypatch, out, scan):
    monkeypatch.setattr(m.MYPScraper, "scan", scan)
    monkeypatch.setattr(sys, "argv", ["scan", "-o", str(out)])
    m.main()


def _summary(xlsx, tmp_path):
    md = tmp_path / "out.md"
    assert build_markdown(str(xlsx), str(md), scan_type="daily") == 0
    return md.read_text(encoding="utf-8")


def test_summary_avisa_coleta_parcial_e_aviso_some_no_scan_completo(monkeypatch, tmp_path):
    out = tmp_path / "g1.xlsx"

    def parcial(self, **kw):
        self.cards = [_card()]
        raise m.ScanInterrupted("HTTP 429 persistente")
    with pytest.raises(SystemExit):
        _run_main(monkeypatch, out, parcial)
    text = _summary(out, tmp_path)
    assert "COLETA PARCIAL" in text and "HTTP 429 persistente" in text

    _run_main(monkeypatch, out, lambda self, **kw: [_card()])
    assert "COLETA PARCIAL" not in _summary(out, tmp_path)


def test_aggregate_repassa_chunk_parcial(monkeypatch, tmp_path):
    import myp_aggregate
    a, b, full = tmp_path / "a.xlsx", tmp_path / "b.xlsx", tmp_path / "full.xlsx"
    generate_xlsx([_card()], str(a), 0.30)
    generate_xlsx([_card(product_url="https://x/2")], str(b), 0.30)
    m.write_status(b, ["HTTP 429"], status="partial")
    monkeypatch.setattr(sys, "argv", ["agg", str(a), str(b), "-o", str(full)])
    assert myp_aggregate.main() == 0
    assert "b.xlsx: HTTP 429" in _summary(full, tmp_path)


def test_scan_avisa_filtro_sem_edicao_e_edicao_vazia(monkeypatch):
    sc = MYPScraper(delay=0.0)
    monkeypatch.setattr(m, "fetch_usd_brl", lambda s: 5.0)
    sc.get_all_editions = lambda: [{"title": "Alfa", "url": "u1"}, {"title": "Beta", "url": "u2"}]
    sc.get_edition_products = lambda url: ["p"] if url == "u1" else []
    sc.scrape_product = lambda url, ed: _card()
    sc.scan(edition_filter=["Alfa", "Beta", "Gama"])
    joined = " | ".join(sc.coverage_warnings)
    assert "Gama" in joined and "Beta" in joined and "Alfa" not in joined


def test_chunk_com_edicoes_mas_zero_produtos_nao_sai_como_sucesso(monkeypatch, tmp_path):
    def scan(self, **kw):
        self._editions_matched, self._editions_selected = 6, 1
        self._stats["pages_fetched"] = 3
        return []
    monkeypatch.setattr(m.MYPScraper, "scan", scan)
    monkeypatch.setattr(sys, "argv", ["scan", "-o", str(tmp_path / "c.xlsx"),
                                      "--chunk-total", "6", "--editions", "Alfa"])
    with pytest.raises(SystemExit) as exc:
        m.main()
    assert exc.value.code == 1


# ── checkpoint velho não vira preço atual ────────────────────────────────
@pytest.mark.parametrize("horas,retoma", [(2, True), (30, False)])
def test_checkpoint_so_retoma_coleta_recente(tmp_path, horas, retoma):
    path = str(tmp_path / "x.resume.json")
    sc = MYPScraper(delay=0.0)
    sc.cards = [_card()]
    sc._save_checkpoint(path, {"u1"})
    data = json.load(open(path, encoding="utf-8"))
    data["started_at"] = time.time() - horas * 3600
    json.dump(data, open(path, "w", encoding="utf-8"))
    novo = MYPScraper(delay=0.0)
    done = novo._load_checkpoint(path)
    assert (done == {"u1"}) is retoma and bool(novo.cards) is retoma


# ── referência `mid` (sem venda) sai identificada ────────────────────────
def _fixture_sem_market():
    data = json.loads(json.dumps(_variants_fixture()))
    for st in data["sets"].values():
        for r in st["prices"]:
            r["midPrice"], r["marketPrice"] = 999.0, None
    return data


def test_referencia_mid_vai_para_review():
    sc = MYPScraper(delay=0.0, tcg_source="tcgcsv")
    sc.fx_usd_brl = 5.0
    sc.session = _variants_session(_fixture_sem_market())
    assert sc._prefill_tcgcsv_set(*SSP)
    cid, cands = next((k, v) for k, v in sc._tcgcsv_candidates.items() if len(v) == 1)
    num = cands[0]["number"]
    q = sc._tcgcsv_quote(f"X ({num})", SSP[1], [None])
    assert q["usd"] == 999.0          # o preço não muda…
    assert q["status"] == "REVIEW" and "mid" in q["reason"], q   # …mas é identificado


def test_referencia_mid_pokemontcg_vai_para_review():
    sc = MYPScraper(delay=0.0, tcg_source="pokemontcg")
    sc.fx_usd_brl = 5.0

    class _R:
        status_code = 200
        def json(self):
            return {"data": {"tcgplayer": {"prices": {"holofoil": {"market": None, "mid": 80}}}}}
    sc.session = type("S", (), {"get": lambda self, url, **k: _R()})()
    _pages(sc, {BASE: _variant_page("Y (001/191)", "100,00", [("60,00", ""), ("70,00", "")])})
    card = sc.scrape_product(BASE, SSP[1])
    assert card.tcg_real_usd == 80 and card.match_status == "REVIEW"


# ── tcgcsv: falha passageira ─────────────────────────────────────────────
def test_tcgcsv_falha_passageira_nao_derruba_preco_real(monkeypatch):
    monkeypatch.setattr(m.time, "sleep", lambda s: None)
    sc = MYPScraper(delay=0.0, tcg_source="tcgcsv")
    good, calls = _variants_session(_variants_fixture()), []

    class _Flaky:
        def get(self, url, **kw):
            calls.append(url)
            if len(calls) == 1:
                raise ConnectionError("reset")
            return good.get(url, **kw)
    sc.session = _Flaky()
    assert sc._prefill_tcgcsv_set(*SSP), "1 falha de rede tirou o preço real da run inteira"


def test_tcgcsv_fora_do_ar_vira_ressalva(monkeypatch):
    monkeypatch.setattr(m.time, "sleep", lambda s: None)
    sc = MYPScraper(delay=0.0, tcg_source="tcgcsv")

    class _Down:
        def get(self, url, **kw):
            raise ConnectionError("down")
    sc.session = _Down()
    assert not sc._prefill_tcgcsv_set(*SSP)
    assert any("tcgcsv" in w for w in sc.coverage_warnings)


# ── galerias (GG/TG/SV) com preço real ───────────────────────────────────
def _galeria_scraper():
    data = {"groups": [{"groupId": 1, "name": "Crown Zenith", "abbreviation": "CRZ"},
                       {"groupId": 2, "name": "SWSH: Crown Zenith: Galarian Gallery",
                        "abbreviation": "CRZ:GG"}],
            "sets": {}}
    for gid, pid, name, num, usd in ((1, 10, "Oddish", "044/159", 0.1),
                                     (2, 20, "Mewtwo VSTAR", "GG44/GG70", 100.0)):
        data["sets"][str(gid)] = {
            "products": [{"productId": pid, "name": name,
                          "extendedData": [{"name": "Number", "value": num}]}],
            "prices": [{"productId": pid, "marketPrice": usd, "midPrice": usd,
                        "subTypeName": "Holofoil"}]}
    sc = MYPScraper(delay=0.0, tcg_source="tcgcsv")
    sc.fx_usd_brl = 5.0
    sc.session = _variants_session(data)
    assert sc._prefill_tcgcsv_set("swsh12pt5", "Crown Zenith")
    return sc


def test_galeria_usa_preco_real_e_nao_confunde_com_o_numero_comum():
    sc = _galeria_scraper()
    _pages(sc, {BASE: _variant_page("Mewtwo VSTAR (GG44/GG70)", "900,00",
                                    [("300,00", ""), ("310,00", "")])})
    card = sc.scrape_product(BASE, "Crown Zenith")
    assert (card.tcg_source, card.tcg_product_id) == ("tcgcsv", 20), card
    assert card.tcg_player_price == 500.0 and card.match_status == "VERIFIED"
    assert sc._cid_for("Oddish (044/159)", "Crown Zenith") == "swsh12pt5-44"
    assert sc._cid_for("X (TG01/TG30)", "Crown Zenith") is None   # prefixo de outro set


def test_abreviacoes_das_galerias_sao_unicas_no_dump_real():
    from collections import Counter
    from pathlib import Path
    groups = json.loads((Path(__file__).parent / "test_tcgcsv_groups_fixture.json")
                        .read_text(encoding="utf-8"))
    n = Counter(str(g["abbreviation"]).upper() for g in groups)
    names = {str(g["abbreviation"]).upper(): g["name"] for g in groups}
    for setcode, (_p, abbr) in m.TCGCSV_SUBSETS.items():
        assert n[abbr] == 1, abbr
        assert any(w in names[abbr] for w in ("Gallery", "Shiny Vault")), names[abbr]


# ── deal em outro acabamento da mesma página ─────────────────────────────
def _duas_versoes(offers, tmp=None):
    data = {"groups": [{"groupId": 1, "name": "EX", "abbreviation": "SSP"}],
            "sets": {"1": {
                "products": [{"productId": 7, "name": "Gengar",
                              "extendedData": [{"name": "Number", "value": "010/191"}]}],
                "prices": [{"productId": 7, "marketPrice": p, "midPrice": p, "subTypeName": s}
                           for s, p in (("Normal", 10.0), ("Reverse Holofoil", 60.0))]}}}
    sc = MYPScraper(delay=0.0, tcg_source="tcgcsv")
    sc.session = _variants_session(data)
    sc.fx_usd_brl = 5.0
    sc.get_all_editions = lambda: [{"title": SSP[1], "url": "ed"}]
    sc.get_edition_products = lambda url: [BASE]
    _pages(sc, {BASE: _variant_page("Gengar (010/191)", "50,00", offers)})
    return sc


@pytest.mark.parametrize("normal", ["55,00", "15,00"])    # acima e abaixo do piso
def test_reverse_barato_nao_fica_escondido_atras_da_normal(monkeypatch, tmp_path, normal):
    monkeypatch.setattr(m, "fetch_usd_brl", lambda s: 5.0)
    sc = _duas_versoes([(normal, "Normal"), ("100,00", "Reverse"), ("120,00", "Reverse")])
    cards = sc.scan()
    rev = [c for c in cards if c.tcg_finish == "Reverse Holofoil"]
    assert len(rev) == 1, "Reverse a R$100 (ref R$300) não apareceu"
    assert (rev[0].myp_lowest_en_nm, rev[0].tcg_player_price) == (100.0, 300.0)
    assert rev[0].en_nm_sellers == 2 and abs(rev[0].margin_pct - 2 / 3) < 1e-9
    xlsx = tmp_path / "x.xlsx"
    generate_xlsx(cards, str(xlsx), 0.30)
    assert "Gengar 010/191 — versão Reverse Holofoil" in _summary(xlsx, tmp_path)


def test_outro_acabamento_nao_inventa_deal(monkeypatch):
    monkeypatch.setattr(m, "fetch_usd_brl", lambda s: 5.0)
    # Reverse caro; rótulo não verificável; e mesma versão com rótulo diferente.
    sc = _duas_versoes([("15,00", ""), ("280,00", "Reverse"), ("60,00", "Altered Art"),
                        ("52,00", "Normal")])
    cards = sc.scan()   # as ofertas aparecem (r7), nenhuma como deal
    assert cards and not [c for c in cards if c.match_status == "VERIFIED" and m.margem_passa(c.margin_pct, 0.30)]


# ── 2ª passada: checkpoint parado, página quebrada, cortes da entrega ────
def test_checkpoint_parado_e_de_outra_solicitacao(tmp_path):
    """Regra do DELIVERY_CHAT.md: mesmo no mesmo dia, não reaproveitar preço."""
    path = str(tmp_path / "x.resume.json")
    sc = MYPScraper(delay=0.0)
    sc.cards = [_card()]
    sc._save_checkpoint(path, {"u1"})
    data = json.load(open(path, encoding="utf-8"))
    data["started_at"] = data["saved_at"] = time.time() - 5 * 3600
    json.dump(data, open(path, "w", encoding="utf-8"))
    novo = MYPScraper(delay=0.0)
    assert novo._load_checkpoint(path) == set() and novo.cards == []


def _http_500(sc, broken, monkeypatch, pages):
    import requests
    monkeypatch.setattr(m.time, "sleep", lambda s: None)

    class _S:
        headers = {}

        def get(self, url, **kw):
            r = requests.Response()
            r.status_code, r.url = (500 if broken(url) else 200), url
            r._content = pages(url).encode("utf-8")
            r.encoding = "utf-8"
            return r
    sc.session = _S()


def _pagina(url):
    return _variant_page("Gengar (010/191)", "300,00", [("100,00", ""), ("110,00", "")])


@pytest.mark.parametrize("jogo", ["pokemon", "dbz", "op"])
def test_pagina_quebrada_e_pulada_com_ressalva(monkeypatch, tmp_path, jogo):
    sc, run = _scan_de(jogo, ["p1", "p2", "p3"], monkeypatch)
    _http_500(sc, lambda u: u.endswith("p2"), monkeypatch, _pagina)
    n = run(checkpoint_path=str(tmp_path / "c.json"))
    assert n == 2, "a página quebrada derrubou as outras cartas"
    assert any("p2" in w for w in sc.delivery_warnings())


@pytest.mark.parametrize("jogo", ["pokemon", "dbz", "op"])
def test_site_fora_do_ar_ainda_interrompe(monkeypatch, jogo):
    sc, run = _scan_de(jogo, ["p1", "p2", "p3", "p4"], monkeypatch)
    _http_500(sc, lambda u: not u.endswith("p1"), monkeypatch, _pagina)
    with pytest.raises(m.ScanInterrupted):
        run()


def _scan_de(jogo, produtos, monkeypatch):
    urls = [f"https://mypcards.com/x/produto/{p}" for p in produtos]
    if jogo == "pokemon":
        monkeypatch.setattr(m, "fetch_usd_brl", lambda s: None)
        sc = MYPScraper(delay=0.0)
        sc.get_all_editions = lambda: [{"title": "E", "url": "ed"}]
        sc.get_edition_products = lambda u: urls
        return sc, lambda **k: len(sc.scan(**k))
    import myp_dbz_scanner as d
    import myp_op_scanner as o
    index = {"groups": [], "by_code": {"X": []}, "by_group": {}}
    sec = "dbsfusion" if jogo == "dbz" else "onepiece"
    ed = {"title": "E", "url": "ed", "section": sec, "myp_code": None}
    if jogo == "dbz":
        sc = d.MYPDbzScraper(delay=0.0, sections=(("dbsfusion", 80),))
        sc.indices = {80: index}
        run = sc.scan_dbz
    else:
        sc = o.MYPOpScraper(delay=0.0)
        sc.op_index = index
        run = sc.scan_op
    sc.get_section_editions = lambda *a: [ed]
    sc.get_section_products = lambda *a: urls
    return sc, lambda **k: sum(map(len, run(5.0, **k)))


@pytest.mark.parametrize("jogo", ["dbz", "op"])
def test_dbz_op_avisam_filtro_edicao_vazia_e_preco_que_nao_carregou(monkeypatch, jogo):
    sc, _ = _scan_de(jogo, [], monkeypatch)
    idx = sc.indices[80] if jogo == "dbz" else sc.op_index
    idx["groups"] = [{"groupId": 9, "name": "Romance", "abbreviation": "ZZ"}]
    idx["failed_groups"] = {9}
    sec = "dbsfusion" if jogo == "dbz" else "onepiece"
    sc.get_section_editions = lambda *a: [
        {"title": "Romance", "url": "e", "section": sec, "myp_code": None}]
    (sc.scan_dbz if jogo == "dbz" else sc.scan_op)(5.0, edition_filter=["romance", "Gama"])
    joined = " | ".join(sc.delivery_warnings())
    assert "Gama" in joined and "nenhum produto" in joined and "tcgcsv" in joined, joined


@pytest.mark.parametrize("jogo", ["dbz", "op"])
def test_entrega_dbz_op_mostra_todos_os_deals(tmp_path, jogo):
    if jogo == "dbz":
        from myp_dbz_scanner import DbzCardData as C, SemRefRow as S, generate_dbz_xlsx as gen
        from myp_dbz_summary import build_markdown as md
    else:
        from myp_op_scanner import OpCardData as C, OpSemRefRow as S, generate_op_xlsx as gen
        from myp_op_summary import build_markdown as md

    def card(i, **k):
        return C(name=f"Carta{i:03d}", en_name=f"Carta{i:03d}", product_url=f"https://x/{i}",
                 tcg_url="https://t/1", myp_lowest_en_nm=60.0, tcg_usd=20.0, tcg_brl=100.0,
                 margin_pct=0.4, roi_pct=0.66, margin_brl=40.0, en_nm_sellers=3, **k)
    cards = ([card(i) for i in range(60)]
             + [card(i, single_en_seller_risk=True) for i in range(100, 160)])
    semref = [S(name=f"Sem{i:03d}", en_name=f"Sem{i:03d}", product_url="https://x",
                myp_lowest_en_nm=60.0, motivo="m") for i in range(60)]
    x, out = tmp_path / "a.xlsx", tmp_path / "a.md"
    gen(cards, semref, str(x), 0.30, 5.0)
    assert md(str(x), str(out)) == 0
    text = out.read_text(encoding="utf-8")
    faltam = [c.name for c in cards if c.name not in text] + [
        s.name for s in semref if s.name not in text]
    assert not faltam, f"{len(faltam)} linhas sumiram da entrega"


def test_corte_com_casa_decimal_chega_inteiro_na_entrega(tmp_path):
    x = tmp_path / "x.xlsx"
    generate_xlsx([_card(margin_pct=0.322, name="Abaixo (001/100)"),
                   _card(margin_pct=0.33, name="Acima (002/100)")], str(x), 0.325)
    text = _summary(x, tmp_path)
    assert "Acima" in text and "Abaixo" not in text and "32.5%" in text


def test_tudo_abaixo_do_piso_nao_e_scanner_quebrado(monkeypatch, tmp_path):
    def scan(self, **kw):
        self._editions_matched = self._editions_selected = 1
        self._stats["skipped_low_price"] = 12
        return []
    out = tmp_path / "barata.xlsx"
    _run_main(monkeypatch, out, scan)      # antes: SystemExit(1)
    assert "Nenhum deal limpo" in _summary(out, tmp_path)


def test_pagina_lida_na_retomada_perde_a_ressalva():
    sc = MYPScraper(delay=0.0)
    sc._skip_failed_page("página de carta", "u", m.PageFailed("HTTP 500"))
    assert len(sc.delivery_warnings()) == 1
    sc._page_ok("u")
    assert sc.delivery_warnings() == []


# ── achados da revisão independente ──────────────────────────────────────
@pytest.mark.parametrize("ordem", [("Normal", "Reverse"), ("Reverse", "Normal")])
def test_empate_de_preco_nao_esconde_o_acabamento_caro(monkeypatch, ordem):
    monkeypatch.setattr(m, "fetch_usd_brl", lambda s: 5.0)
    sc = _duas_versoes([("60,00", ordem[0]), ("60,00", ordem[1])])
    cards = sc.scan()   # o Reverse é mais caro (r7): fica na linha a conferir, com os dois rótulos
    assert [c.tcg_finish for c in cards if c.match_status == "VERIFIED"] == ["Normal"]
    assert any(set(c.myp_finish.split("/")) == {"Normal", "Reverse"} for c in cards if c.match_status == "REVIEW")


def test_rotulo_nao_verificavel_barato_nao_esconde_a_versao_verificada(monkeypatch):
    monkeypatch.setattr(m, "fetch_usd_brl", lambda s: 25.0)     # Normal = R$250
    sc = _duas_versoes([("60,00", "Altered Art"), ("70,00", "Normal")])
    got = {(c.match_status, c.myp_lowest_en_nm) for c in sc.scan()}
    assert got == {("REVIEW", 60.0), ("VERIFIED", 70.0)}


@pytest.mark.parametrize("jogo", ["pokemon", "dbz", "op"])
def test_catalogo_fora_do_ar_nao_apaga_o_checkpoint(monkeypatch, tmp_path, jogo):
    path = str(tmp_path / "c.json")
    sc, run = _scan_de(jogo, ["p1"], monkeypatch)
    _http_500(sc, lambda u: False, monkeypatch, _pagina)
    monkeypatch.setattr("os.remove", lambda p: None)            # guarda o checkpoint
    assert run(checkpoint_path=path) == 1

    sc, run = _scan_de(jogo, ["p1"], monkeypatch)

    def caiu(*a):
        raise m.ScanInterrupted("HTTP 429")
    sc.get_all_editions = sc.get_section_editions = caiu
    with pytest.raises(m.ScanInterrupted):
        run(checkpoint_path=path, resume=True)
    lidas = {"pokemon": sc.cards, "dbz": getattr(sc, "semref", 0),
             "op": getattr(sc, "semref", 0)}[jogo]
    assert len(lidas) == 1, "o progresso salvo não estava na memória quando a coleta caiu"


def test_titulo_bilingue_de_galeria():
    assert m.clean_card_name("Mewtwo V-ASTRO (GG44/GG70)Mewtwo VSTAR") == "Mewtwo V-ASTRO (GG44/GG70)"
    assert m.clean_card_name("Flareon (RC28/RC32)Flareon") == "Flareon (RC28/RC32)Flareon"


def test_um_vendedor_e_lista_pela_metade_nao_sai_como_limpo(tmp_path):
    x = tmp_path / "x.xlsx"
    generate_xlsx([_card(name="Ambas (001/100)", single_en_seller_risk=True,
                         en_truncation_risk=True), _card(name="Boa (002/100)")], str(x), 0.30)
    text = _summary(x, tmp_path)
    limpos = text.split("Deals limpos")[1].split("\n## ")[0]
    assert "Boa" in limpos and "Ambas" not in limpos and "só 1 vendedor" in text


def test_aggregate_mantem_a_gravidade_do_chunk(monkeypatch, tmp_path):
    import myp_aggregate
    a, full = tmp_path / "a.xlsx", tmp_path / "full.xlsx"
    generate_xlsx([_card()], str(a), 0.30)
    m.write_status(a, ["HTTP 429"], status="partial")
    monkeypatch.setattr(sys, "argv", ["agg", str(a), "-o", str(full)])
    assert myp_aggregate.main() == 0
    assert "COLETA PARCIAL" in _summary(full, tmp_path)
