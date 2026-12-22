"""Sinais contra oferta falsa no Pokémon: possível lixo e referência volátil (offline)."""
import pytest
from openpyxl import load_workbook

import myp_arbitrage_scanner as m
from myp_aggregate import load_chunk_cards
from myp_arbitrage_scanner import MYPScraper, generate_xlsx
from test_revisao_2026_12_22 import BASE, _card, _pages, _summary
from test_v5_8_offline import SSP, _variant_page, _variants_session


def _scan(monkeypatch, offers, prices):
    """prices: (acabamento, market, mid, menor anúncio) em US$; câmbio 5."""
    monkeypatch.setattr(m, "fetch_usd_brl", lambda s: 5.0)
    data = {"groups": [{"groupId": 1, "name": "EX", "abbreviation": "SSP"}],
            "sets": {"1": {
                "products": [{"productId": 7, "name": "Gengar",
                              "extendedData": [{"name": "Number", "value": "010/191"}]}],
                "prices": [{"productId": 7, "subTypeName": s, "marketPrice": mk,
                            "midPrice": md, "lowPrice": lo} for s, mk, md, lo in prices]}}}
    sc = MYPScraper(delay=0.0, tcg_source="tcgcsv")
    sc.session = _variants_session(data)
    sc.get_all_editions = lambda: [{"title": SSP[1], "url": "ed"}]
    sc.get_edition_products = lambda url: [BASE]
    _pages(sc, {BASE: _variant_page("Gengar (010/191)", "50,00", offers)})
    return sc, sc.scan()


def _um(monkeypatch, buy, market, low):
    _, cards = _scan(monkeypatch, [(buy, "Normal")] * 2, [("Normal", market, market, low)])
    assert len(cards) == 1
    return cards[0]


def _secao(md, titulo):
    """Texto de UMA seção '## …' da entrega ('' se não existe)."""
    return next((s for s in md.split("\n## ")[1:] if titulo in s.split("\n")[0]), "")


@pytest.mark.parametrize("buy,market,low,lixo,volatil", [
    ("60,00", 20.0, 18.0, False, False),    # 40% de margem, anúncios coerentes
    ("50,00", 20.0, 18.0, False, False),    # exatamente metade: ainda não é lixo
    ("99,00", 40.0, 36.0, True, False),     # um pouco abaixo da metade
    ("60,00", 20.0, 45.0, False, True),     # menor anúncio muito acima da referência
    ("60,00", 20.0, 9.0, False, True),      # muito abaixo
    ("60,00", 20.0, 10.0, False, False),    # exatamente 2×: não é volátil
    ("60,00", 20.0, None, False, False),    # sem anúncio: sem sinal, nada inventado
    ("60,00", 20.0, 0, False, False),
])
def test_limites_dos_sinais(monkeypatch, buy, market, low, lixo, volatil):
    card = _um(monkeypatch, buy, market, low)
    assert (card.flag_lixo, card.flag_ref_volatil) == (lixo, volatil)
    assert card.tcg_low_usd == (low or None)


def test_sinal_nao_muda_preco_nem_margem(monkeypatch):
    a, b = _um(monkeypatch, "60,00", 20.0, 18.0), _um(monkeypatch, "60,00", 20.0, 2.0)
    assert b.flag_ref_volatil and not a.flag_ref_volatil
    assert (a.margin_pct, a.tcg_player_price, a.roi_pct) == (b.margin_pct, b.tcg_player_price, b.roi_pct)


def test_cada_acabamento_usa_o_seu_menor_anuncio(monkeypatch):
    sc, cards = _scan(
        monkeypatch,
        [("60,00", "Normal")] * 2 + [("180,00", "Reverse")] * 2,
        [("Normal", 20.0, 20.0, 5.0), ("Reverse Holofoil", 60.0, 60.0, 55.0)])
    by = {c.tcg_finish: c for c in cards}
    assert by["Normal"].flag_ref_volatil and by["Normal"].tcg_low_usd == 5.0
    # a linha extra é cópia da principal: não pode herdar o sinal dela
    assert not by["Reverse Holofoil"].flag_ref_volatil
    assert by["Reverse Holofoil"].tcg_low_usd == 55.0
    assert sc._stats["ref_volatile_flags"] == 1


def test_rota_pokemontcg_usa_low_da_variante_que_deu_o_preco():
    prices = {"holofoil": {"market": 80.0, "low": 70.0}, "normal": {"market": 20.0, "low": 6.0}}
    assert MYPScraper._min_tcg_usd(prices) == 20.0
    assert MYPScraper._low_of_ref(prices) == 6.0
    assert MYPScraper._low_of_ref({"normal": {"market": 20.0}}) is None
    assert MYPScraper._low_of_ref({}) is None


def test_fallback_do_myp_nao_ganha_sinal():
    sc = MYPScraper(delay=0.0)
    _pages(sc, {BASE: _variant_page("Gengar (010/191)", "900,00", [("100,00", "Normal")])})
    card = sc.scrape_product(BASE, "Edição sem mapa")
    assert card.tcg_source == "myp_estat"
    assert not card.flag_lixo and not card.flag_ref_volatil and card.tcg_low_usd is None


def test_entrega_separa_e_nenhum_deal_some(tmp_path):
    mk = lambda n, **kw: _card(name=f"{n} (058/102)", match_status="VERIFIED",
                               margin_pct=0.4, **kw)
    cards = [
        mk("Limpa", tcg_low_usd=22.0),
        mk("Lixo", flag_lixo=True, tcg_low_usd=22.0),
        mk("Volatil", flag_ref_volatil=True, tcg_low_usd=5.0),
        _card(name="Ambos (058/102)", match_status="REVIEW", match_reason="variante X",
              margin_pct=0.4, flag_lixo=True),
    ]
    out = tmp_path / "x.xlsx"
    generate_xlsx(cards, str(out), threshold=0.30)
    md = _summary(out, tmp_path)
    limpos, preco = _secao(md, "Deals limpos"), _secao(md, "preço a validar")
    variante = _secao(md, "variante/acabamento")
    assert "Limpa" in limpos and not any(n in limpos for n in ("Lixo", "Volatil", "Ambos"))
    assert "Lixo" in preco and "abaixo da metade" in preco
    assert "Volatil" in preco and "US$" in preco and "5.00" in preco.replace(",", ".")
    assert "Limpa" not in preco and "Ambos" not in preco
    assert "Ambos" in variante and "variante X" in variante and "abaixo da metade" in variante
    assert "**🚩 Preço a validar:** 2" in md
    # tabela alinhada: toda linha com o nº de colunas do cabeçalho
    linhas = [l for l in preco.splitlines() if l.startswith("|")]
    assert len({l.count("|") for l in linhas}) == 1 and len(linhas) == 4

    wb = load_workbook(out)
    names = lambda s: {r[0] for r in wb[s].iter_rows(min_row=2, values_only=True)}
    assert {"Lixo (058/102)", "Volatil (058/102)"} <= names("🚨 Validate Manually")
    assert "Limpa (058/102)" not in names("🚨 Validate Manually")


def test_sinais_sobrevivem_ao_aggregate(tmp_path):
    out = tmp_path / "chunk.xlsx"
    generate_xlsx([_card(flag_lixo=True, flag_ref_volatil=True, tcg_low_usd=5.0)],
                  str(out), threshold=0.30)
    back = load_chunk_cards(out)[0]
    assert (back.flag_lixo, back.flag_ref_volatil, back.tcg_low_usd) == (True, True, 5.0)
    out2 = tmp_path / "ok.xlsx"
    generate_xlsx([_card()], str(out2), threshold=0.30)
    back = load_chunk_cards(out2)[0]
    assert (back.flag_lixo, back.flag_ref_volatil, back.tcg_low_usd) == (False, False, None)
