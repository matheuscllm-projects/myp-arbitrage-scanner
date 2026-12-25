"""r7: a mesma decisão (limpa ou a conferir) nos três jogos, com o índice montado pelos construtores de verdade a
partir de uma resposta inventada do tcgcsv. Entra só por funções que já existiam no 2ebaf14. Offline."""
import functools

import pytest
from bs4 import BeautifulSoup

import myp_dbz_scanner as D
import myp_op_scanner as O
from myp_arbitrage_scanner import MYPScraper
from test_precos_rodada_b import R, V, _agrega, _linha
from test_v5_8_offline import _seller_row

NM = "NM - Quase nova"
JOGOS = ["dbz", "op"]


def _indice(monkeypatch, jogo, produtos):
    """produtos: [(nome, {acabamento: market | None})], todos com o mesmo número."""
    mod = D if jogo == "dbz" else O
    numero = "FB01-001" if jogo == "dbz" else "OP01-025"

    def fake(session, url, cache_file, cache_hours):
        if url.endswith("/groups"):
            return {"results": [{"groupId": 1, "name": "Set", "abbreviation": "S"}]}
        if url.endswith("/products"):
            return {"results": [{"productId": i, "name": n, "url": "u",
                                 "extendedData": [{"name": "Number", "value": numero}]}
                                for i, (n, _s) in enumerate(produtos, 1)]}
        return {"results": [{"productId": i, "subTypeName": sub, "marketPrice": v, "lowPrice": v}
                            for i, (_n, subs) in enumerate(produtos, 1) for sub, v in subs.items()]}

    monkeypatch.setattr(mod, "_tcgcsv_json", fake)
    if jogo == "dbz":
        return D.build_category_index(None, 80, None)
    return O.build_op_index(None, None)


@functools.lru_cache(maxsize=None)
def _scraper(jogo):   # criar a sessão HTTP custa caro; a varredura reaproveita
    cls = D.MYPDbzScraper if jogo == "dbz" else O.MYPOpScraper
    return cls(delay=0.0, min_en_sellers=1, tcg_cache_dir=None)


def _oferta(monkeypatch, jogo, titulo, produtos, rotulo="Normal"):
    """A linha que o scrape de verdade produz para uma oferta EN-NM de R$100."""
    return _pagina(monkeypatch, jogo, titulo, produtos, [("100,00", rotulo)])[0]


def _pagina(monkeypatch, jogo, titulo, produtos, ofertas):
    """Todas as linhas que o scrape de verdade produz para uma página com essas ofertas EN-NM."""
    idx = _indice(monkeypatch, jogo, produtos)
    codigo = "FB01-001" if jogo == "dbz" else "OP01-025"
    linhas = "".join(_seller_row("Inglês", NM, preco, foil=rotulo) for preco, rotulo in ofertas)
    html = (f'<html><body><h1>{titulo} ({codigo})</h1><table class="table-striped table-bordered">'
            f'{linhas}</table></body></html>')
    sc = _scraper(jogo)
    if jogo == "dbz":
        sc.indices = {cat: idx for _s, cat in sc.sections}
        scrape, secao = sc.scrape_dbz_product, "dbsfusion"
    else:
        sc.op_index = idx
        scrape, secao = sc.scrape_op_product, "onepiece"
    sc._get = lambda url, save_debug=False: BeautifulSoup(html, "lxml")
    ed = {"title": "Set", "section": secao}
    carta = scrape("u", ed, sc.sections[0][1], 1, 50.0) if jogo == "dbz" else scrape("u", ed, 1, 50.0)
    return [carta, *getattr(sc, "extra_rows", [])] if carta is not None else [None]


def _duvidas(monkeypatch, jogo, *args, **kw):
    carta = _oferta(monkeypatch, jogo, *args, **kw)
    mod = D if jogo == "dbz" else O
    assert carta is not None
    return mod.card_doubts(carta) if hasattr(carta, "finish_doubt") else [carta.motivo]   # aba "Sem Ref"


@pytest.mark.parametrize("jogo", JOGOS)
def test_p1_acabamento_sem_preco_conta(monkeypatch, jogo):
    assert _duvidas(monkeypatch, jogo, "Goku", [("Goku", {"Normal": 3.0, "Foil": None})])


@pytest.mark.parametrize("jogo", JOGOS)
def test_p1_termo_de_versao_no_titulo(monkeypatch, jogo):
    for termo in ("Cosmos Holo", "Winner", "Stamped", "Master Ball"):
        assert _duvidas(monkeypatch, jogo, f"Goku ({termo})", [("Goku", {"Normal": 3.0})]), termo


@pytest.mark.parametrize("jogo", JOGOS)
def test_p1_rotulo_do_vendedor_e_lido(monkeypatch, jogo):
    for rotulo in ("Cosmos Holo", "Prize Pack Holo", "Mirror", "Foil"):
        assert _duvidas(monkeypatch, jogo, "Goku", [("Goku", {"Normal": 3.0})], rotulo=rotulo), rotulo


@pytest.mark.parametrize("jogo", JOGOS)
def test_p1_versao_mais_cara(monkeypatch, jogo):
    produtos = [("Goku", {"Normal": 3.0}), ("Goku (Parallel)", {"Normal": 30.0})]
    assert any("mais cara" in m for m in _duvidas(monkeypatch, jogo, "Goku (Parallel)", produtos))


@pytest.mark.parametrize("jogo", JOGOS)
def test_carta_comum_de_acabamento_unico_fica_limpa(monkeypatch, jogo):
    produtos = [("Goku", {"Normal": 3.0}), ("Goku (Parallel)", {"Normal": 30.0})]   # versão barata derruba a comum: ver test_r8
    for rotulo in ("Normal", ""):
        assert _duvidas(monkeypatch, jogo, "Goku", produtos, rotulo=rotulo) == [], rotulo


def _pokemon(rotulo, titulo="Pikachu", subs=("Holofoil",)):
    sc = MYPScraper.__new__(MYPScraper)
    sc._cid_for = lambda *a: "x-1"
    sc._tcgcsv_candidates = {"x-1": [{"product_id": 1, "name": "Pikachu", "name_norm": "pikachu", "number": "1/100",
                                      "den": 100, "prices": dict.fromkeys(subs, 10.0), "mid_subs": set(), "lows": {}}]}
    return sc._tcgcsv_quote(f"{titulo} (1/100)", "Set", [rotulo])


@pytest.mark.parametrize("rotulo", ["Cosmos Holo", "Stamped Holo", "Master Ball Foil", "Prize Pack Holo", "Holo Staff",
                                    "1st Edition Holo", "?", "ミラー"])
def test_p1_pokemon_rotulo_so_exato(rotulo):
    assert _pokemon(rotulo)["status"] == "REVIEW"


@pytest.mark.parametrize("titulo", ["Pikachu Staff", "Pikachu (Winner)"])
def test_p1_pokemon_termo_no_titulo(titulo):
    assert _pokemon("Holo", titulo)["status"] == "REVIEW"


@pytest.mark.parametrize("velha_primeiro", [False, True])
def test_duvida_vence_tambem_com_data(monkeypatch, tmp_path, velha_primeiro):
    velha = [_linha(R, 60.0, last_updated="2026-12-24 09:00", myp_finish="Normal")]
    nova = [_linha(V, 60.0, last_updated="2026-12-24 10:00", myp_finish="Normal")]
    chunks = [velha, nova] if velha_primeiro else [nova, velha]
    assert _agrega(monkeypatch, tmp_path, *chunks) == [(R, 60.0)]


@pytest.mark.parametrize("modulo", ["myp_summary", "myp_dbz_summary", "myp_op_summary", "myp_aggregate"])
def test_planilha_de_regra_antiga_e_recusada_sem_apagar(tmp_path, modulo):
    from openpyxl import Workbook

    from margin import COL_MARGEM
    wb = Workbook()
    ws = wb.active
    ws.title = "All EN Cards"
    ws.append(["Card Name", COL_MARGEM, "Match Status", "A conferir"])
    ws.append(["Goku", 0.5, "VERIFIED", ""])
    path = tmp_path / "velha.xlsx"
    wb.save(path)
    mod = __import__(modulo)
    with pytest.raises(ValueError, match="refaça o scan"):
        if modulo == "myp_aggregate":
            mod.load_chunk_cards(path)
        else:
            extra = ("daily",) if modulo == "myp_summary" else ()
            mod.build_markdown(str(path), str(tmp_path / "s.md"), *extra)
    assert path.exists()


@pytest.mark.parametrize("sub", ["?", "_0"])
def test_subtipo_sem_nome_nao_confirma(sub):
    assert _pokemon("Normal", subs=(sub,))["status"] == "REVIEW"


def test_non_foil_no_titulo_nao_escolhe_a_foil(monkeypatch):
    carta = _oferta(monkeypatch, "dbz", "Goku Non Foil", [("Goku Non Foil", {"Normal": 3.0, "Foil": 1.0})], rotulo="")
    assert carta.subtype == "Normal"


@pytest.mark.parametrize("rotulo", ["Mirror", "Altered Art"])
def test_secundario_a_conferir_aparece_e_nao_repete(monkeypatch, rotulo):
    import myp_arbitrage_scanner as m
    from test_revisao_2026_12_22 import _duas_versoes
    monkeypatch.setattr(m, "fetch_usd_brl", lambda s: 25.0)
    sc = _duas_versoes([("60,00", "Normal"), ("70,00", rotulo)])
    assert {(c.match_status, c.myp_lowest_en_nm) for c in sc.scan()} == {("VERIFIED", 60.0), ("REVIEW", 70.0)}
    sc = _duas_versoes([("60,00", rotulo), ("70,00", "Normal")])
    assert sorted(c.myp_lowest_en_nm for c in sc.scan()) == [60.0, 70.0]   # a oferta de 60 sai uma vez só


def test_pokemon_subtipo_sem_preco_conta():
    sc = MYPScraper.__new__(MYPScraper)
    sc._cid_for = lambda *a: "x-1"
    sc._tcgcsv_candidates = {"x-1": [{"product_id": 1, "name": "Pikachu", "name_norm": "pikachu", "number": "1/100",
                                      "den": 100, "prices": {"Holofoil": 10.0}, "subs": {"Holofoil", "Reverse Holofoil"},
                                      "mid_subs": set(), "lows": {}}]}
    assert sc._tcgcsv_quote("Pikachu (1/100)", "Set", ["Foil"])["status"] == "REVIEW"


@functools.lru_cache(maxsize=None)
def _myp():
    return MYPScraper(delay=0.0)


def _pokemon_real(produtos, titulo="Pikachu", rotulo="Holo"):
    """[(nome, {acabamento: market | None})] pelo carregador de verdade do tcgcsv."""
    sc = _myp()
    sc._ptcg_cache, sc._ptcg_low, sc._tcgcsv_cids = {}, {}, set()
    respostas = {
        "1/products": {"results": [{"productId": i, "name": n, "extendedData": [{"name": "Number", "value": "1/100"}]}
                                   for i, (n, _s) in enumerate(produtos, 1)]},
        "1/prices": {"results": [{"productId": i, "subTypeName": s, "marketPrice": v, "lowPrice": v}
                                 for i, (_n, subs) in enumerate(produtos, 1) for s, v in subs.items()]}}
    sc._tcgcsv_get_json = lambda path: respostas[path]
    _cached, sc._tcgcsv_candidates = sc._load_tcgcsv_group("x", 1)
    sc._cid_for = lambda *a: "x-1"
    return sc._tcgcsv_quote(f"{titulo} (1/100)", "Set", [rotulo])


def test_p1_pokemon_termo_fora_da_lista_so_no_titulo():
    assert _pokemon_real([("Pikachu", {"Holofoil": 3.0})], "Pikachu (Galaxy Holo)")["status"] == "REVIEW"


@pytest.mark.parametrize("nome", ["Pikachu (Staff)", "Pikachu (Master Ball Pattern)", "Pikachu (151 Metal Card)"])
def test_p1_pokemon_produto_unico_qualificado_que_a_oferta_nao_diz(nome):
    assert _pokemon_real([(nome, {"Holofoil": 30.0})])["status"] == "REVIEW"


@pytest.mark.parametrize("rotulo,titulo", [("Foil", "Goku Non Foil"), ("Reverse", "Goku Holo")])
def test_rotulo_contra_titulo(monkeypatch, rotulo, titulo):
    produtos = [(titulo, {"Normal": 3.0, "Reverse Holofoil": 4.0} if rotulo == "Reverse" else {"Normal": 3.0, "Foil": 4.0})]
    assert _duvidas(monkeypatch, "dbz", titulo, produtos, rotulo=rotulo)


# base e versão do mesmo número: (produtos, a comum fica limpa?, a versão fica limpa?)
def _base(v):
    return ("Pikachu", {"Normal": v})


VERSAO = ("Pikachu (Parallel)", {"Normal": 3.0})   # oferta R$100, câmbio 50: fora do "possível lixo"


@pytest.mark.parametrize("jogo", ["pokemon", "dbz", "op"])
@pytest.mark.parametrize("produtos,titulo,limpa", [
    ([_base(1.0), VERSAO], "Pikachu", True), ([_base(1.0), VERSAO], "Pikachu (Parallel)", False),
    ([_base(3.9), VERSAO], "Pikachu", False), ([_base(3.9), VERSAO], "Pikachu (Parallel)", True),
    ([_base(None), VERSAO], "Pikachu (Parallel)", False), ([VERSAO], "Pikachu", False),
    ([VERSAO], "Pikachu (Parallel)", True)])
def test_varios_produtos_no_mesmo_numero(monkeypatch, jogo, produtos, titulo, limpa):
    if jogo == "pokemon":
        assert (_pokemon_real(produtos, titulo, "Normal")["status"] == "VERIFIED") is limpa
    else:
        assert (not _duvidas(monkeypatch, jogo, titulo, produtos)) is limpa


# ── piso: a referência não passa do acabamento mais barato do próprio produto ──
@pytest.mark.parametrize("rotulo,sub,motivo", [("Reverse Foil", "Reverse Holofoil", "Reverse mais cara: conferir à mão"),
                                               ("Holo", "Holofoil", "versão mais cara")])
def test_piso_no_proprio_produto_pokemon(rotulo, sub, motivo):
    q = _pokemon_real([("Pikachu", {"Normal": 5.0, sub: 40.0})], rotulo=rotulo)
    assert q["status"] == "REVIEW" and q["reason"].startswith(motivo), q


@pytest.mark.parametrize("jogo", JOGOS)
@pytest.mark.parametrize("rotulo,sub,motivo", [("Reverse", "Reverse Holofoil", "Reverse mais cara: conferir à mão"),
                                               ("Foil", "Foil", "versão mais cara")])
def test_piso_no_proprio_produto(monkeypatch, jogo, rotulo, sub, motivo):
    duvidas = _duvidas(monkeypatch, jogo, "Goku", [("Goku", {"Normal": 1.0, sub: 3.0})], rotulo=rotulo)
    assert any(d.startswith(motivo) for d in duvidas), duvidas


# ── nenhuma oferta some ──
def _linhas(monkeypatch, jogo, ofertas, subs=None):
    cartas = _pagina(monkeypatch, jogo, "Goku", [("Goku", subs or {"Normal": 3.0})], ofertas)
    mod = D if jogo == "dbz" else O
    return [(c.myp_lowest_en_nm, not mod.card_doubts(c), c.en_nm_sellers) for c in cartas if c is not None]


@pytest.mark.parametrize("jogo", JOGOS)
def test_mirror_barata_nao_esconde_a_normal(monkeypatch, jogo):
    assert _linhas(monkeypatch, jogo, [("90,00", "Mirror"), ("100,00", "Normal")]) == [(90.0, False, 2),
                                                                                      (100.0, True, 2)]


@pytest.mark.parametrize("jogo", JOGOS)
def test_piso_vale_por_linha(monkeypatch, jogo):
    assert _linhas(monkeypatch, jogo, [("10,00", "Mirror"), ("80,00", "Normal")]) == [(80.0, True, 2)]


@pytest.mark.parametrize("jogo", JOGOS)
def test_a_mesma_oferta_nao_sai_duas_vezes(monkeypatch, jogo):
    ofertas = [("100,00", "Normal"), ("110,00", "Normal"), ("120,00", "")]
    assert _linhas(monkeypatch, jogo, ofertas) == [(100.0, True, 3)]


@pytest.mark.parametrize("jogo", JOGOS)
def test_scan_leva_todas_as_linhas(monkeypatch, jogo):
    idx = _indice(monkeypatch, jogo, [("Goku", {"Normal": 3.0})])
    codigo = "FB01-001" if jogo == "dbz" else "OP01-025"
    linhas = _seller_row("Inglês", NM, "90,00", foil="Mirror") + _seller_row("Inglês", NM, "100,00")
    html = f'<html><body><h1>Goku ({codigo})</h1><table class="table-striped table-bordered">{linhas}</table></body></html>'
    cls = D.MYPDbzScraper if jogo == "dbz" else O.MYPOpScraper
    sc = cls(delay=0.0, tcg_cache_dir=None)
    secao = sc.sections[0][0] if jogo == "dbz" else "onepiece"
    ed = {"title": "Set", "section": secao, "url": "ed"}
    sc._get = lambda url, save_debug=False: BeautifulSoup(html, "lxml")
    sc.get_section_editions = lambda *a: [ed] if a in ((), (secao,)) else []
    sc.get_editions = lambda: [ed]
    sc.get_section_products = sc.get_edition_products = lambda *a: ["u"]
    if jogo == "dbz":
        sc.indices = {cat: idx for _s, cat in sc.sections}
        cartas, _semref = sc.scan_dbz(50.0)
    else:
        sc.op_index = idx
        cartas, _semref = sc.scan_op(50.0)
    assert sorted(c.myp_lowest_en_nm for c in cartas) == [90.0, 100.0]


@pytest.mark.parametrize("ofertas,precos", [
    ([("60,00", "Normal"), ("300,00", "Altered Art")], [60.0, 300.0]),   # a conferir abaixo do corte
    ([("60,00", "Normal"), ("300,00", "Reverse")], [60.0, 300.0])])
def test_pokemon_oferta_fora_do_corte_nao_some(monkeypatch, ofertas, precos):
    import myp_arbitrage_scanner as m
    from test_revisao_2026_12_22 import _duas_versoes
    monkeypatch.setattr(m, "fetch_usd_brl", lambda s: 25.0)
    assert sorted(c.myp_lowest_en_nm for c in _duas_versoes(ofertas).scan()) == precos


# ── varredura: o esperado é escrito à mão, não sai das tabelas do código ──
N, H, RH, F = "Normal", "Holofoil", "Reverse Holofoil", "Foil"
# rótulo do vendedor -> acabamentos que ele aponta
APONTA = {"": {N, H, F}, "Normal": {N, H, F}, "Foil": {H, RH, F}, "Reverse": {RH}, "Reverse Foil": {RH},
          "Holo": {H, F}, "Holofoil": {H, F}, "Full Art": {H, F}}
TERMOS = ["Cosmos Holo", "Stamped Holo", "Master Ball Foil", "Prize Pack Holo", "Holo Staff", "1st Edition Holo",
          "Mirror", "Altered Art", "Winner", "Prerelease", "Parallel", "Promo Stamp", "?"]
TABELAS = [{N: 3.0}, {H: 3.0}, {RH: 3.0}, {F: 3.0}, {N: 3.0, H: 4.0}, {N: 3.0, RH: 4.0}, {N: 3.0, F: None},
           {H: 3.0, RH: 4.0}, {N: None, F: 3.0}, {F: None, N: 3.0, RH: 4.0}]


def _limpa_esperada(rotulo, titulo_tem_termo, tabela):
    if titulo_tem_termo or rotulo not in APONTA:
        return False
    possiveis = APONTA[rotulo] & set(tabela)
    if not possiveis and rotulo in ("", "Normal") and len(tabela) == 1:
        possiveis = set(tabela)                       # produto de acabamento único
    if len(possiveis) != 1 or tabela[next(iter(possiveis))] is None or (N in tabela and tabela[N] is None):
        return False
    return tabela[next(iter(possiveis))] <= min(v for v in tabela.values() if v is not None)


@pytest.mark.parametrize("jogo", ["pokemon", "dbz", "op"])
def test_varredura_nada_sai_limpo_sem_prova(monkeypatch, jogo):
    erros = []
    for tabela in TABELAS:
        for rotulo in [*APONTA, *TERMOS]:
            for termo in ("", "Cosmos", "Winner"):
                titulo = f"Pikachu ({termo})" if termo else "Pikachu"
                if jogo == "pokemon":
                    q = _pokemon_real([("Pikachu", tabela)], titulo, rotulo)
                    limpa = q["status"] == "VERIFIED" and q["usd"] is not None
                else:
                    carta = _oferta(monkeypatch, jogo, titulo, [("Pikachu", tabela)], rotulo=rotulo)
                    assert carta is not None, (tabela, rotulo, termo)      # não some das duas listas
                    limpa = hasattr(carta, "finish_doubt") and not carta.finish_doubt
                if limpa != _limpa_esperada(rotulo, bool(termo), tabela):
                    erros.append((tabela, rotulo, termo, limpa))
    assert not erros, (len(erros), erros[:10])
