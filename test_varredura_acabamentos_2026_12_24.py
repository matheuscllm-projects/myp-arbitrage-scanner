"""Varredura (24/12/2026): todo rótulo de acabamento que o código conhece, contra produtos com um e com vários
acabamentos. Só sai VERIFIED o rótulo que aponta um único preço. O significado está escrito aqui, à mão."""
import pytest

import finish_rule
import myp_aggregate
import myp_dbz_scanner as D
from myp_arbitrage_scanner import MYPScraper

N, H, R, E1, UN = "Normal", "Holofoil", "Reverse Holofoil", "1st Edition", "Unlimited"
# rótulo do MYP -> subtipos que ele pode ser; None = nunca decide. Reverse e 1ª edição vêm ditas no rótulo.
MEANING = {"": {N, H, UN}, "Normal": {N, H, UN}, "Regular": {N, H, UN}, "Comum": {N, H, UN},
           "Padrão": {N, H, UN}, "Non Foil": {N, H, UN}, "Sem Foil": {N, H, UN},
           "Foil": {H, R}, "Reverse": {R}, "Reverse Foil": {R}, "Holo": {H}, "Holo Foil": {H},
           "Full Art": None,   # r9: "full art" é palavra que o produto não diz
           "Altered Art": None, "Mirror": None, "Mirror Foil": None, "Reverse Mirror": None, "Master Ball": None,
           "1st Edition": None, "Etched": None, None: {N, H, R, E1, UN}}
TABLES = [{N}, {H}, {R}, {N, R}, {H, R}, {N, H}, {N, H, R}, {E1, UN}]


def _quote(label, subs, name="Pikachu", extra=()):
    sc = MYPScraper.__new__(MYPScraper)
    cand = lambda n, pid, prices: {"product_id": pid, "name": n, "name_norm": n.lower(), "number": "1/100",
                                   "den": 100, "prices": prices, "mid_subs": set(), "lows": {}}
    cands = [cand(name, 1, {s: 10.0 + i for i, s in enumerate(sorted(subs))})]
    cands += [cand(n, 2 + i, {H: p}) for i, (n, p) in enumerate(extra)]
    sc._cid_for = lambda *a: "x-1"
    sc._tcgcsv_candidates = {"x-1": cands}
    return sc._tcgcsv_quote(f"{name} (1/100)", "Set", [label])


@pytest.mark.parametrize("label", list(MEANING), ids=str)
def test_so_sai_confirmado_o_rotulo_que_aponta_um_preco(label):
    for subs in TABLES:
        means = MEANING[label]
        possiveis = subs & means if means else set()
        if not possiveis and means and N in means and len(subs) == 1:
            possiveis = subs                       # produto de acabamento único
        # r7: o preço sobe na ordem alfabética, então só o primeiro acabamento está no piso
        assert (_quote(label, subs)["status"] == "VERIFIED") == (possiveis == {min(subs)}), (label, subs)


@pytest.mark.parametrize("label,subs,motivo", [("Foil", {H, R}, "Foil com mais de um"), ("", {N, H}, "sem rótulo"),
                                               ("", {N, UN}, "sem rótulo"), ("Normal", {N, H}, "rótulo Normal")])
def test_motivo_proprio_por_caso(label, subs, motivo):
    assert _quote(label, subs)["reason"].startswith(motivo)


@pytest.mark.parametrize("label,subs", [("", {N, R}), ("Normal", {N, R})])
def test_fora_da_duvida(label, subs):
    assert _quote(label, subs)["status"] == "VERIFIED"


def test_versao_mais_cara_que_a_comum_vai_a_conferir():
    q = _quote("Holo", {H}, name="Pikachu Master Ball Pattern", extra=[("Pikachu", 2.0)])
    assert q["status"] == "REVIEW" and "mais cara" in q["reason"]


@pytest.mark.parametrize("title,prices,duvida", [
    ("Goku", {"Normal": 1.0}, False), ("Goku", {"Normal": 1.0, "Foil": 2.0}, True), ("Goku", {"Normal": 1.0, "Foil": None}, True),
    ("Goku Foil", {"Normal": 1.0, "Foil": 2.0}, True), ("Goku Foil", {"Foil": 1.0, "Holofoil": 2.0}, True),
    ("Goku Mirror", {"Normal": 1.0}, True)])
def test_dbz_e_op(title, prices, duvida):
    priced = {k: v for k, v in prices.items() if v is not None}
    assert bool(finish_rule.check([None], title, "Goku", set(prices), priced, by_name=True)[1]) is duvida


@pytest.mark.parametrize("inverte", [False, True])
def test_mesmo_preco_a_leitura_com_duvida_vence(inverte):
    from test_precos_rodada_b import R as REV, V, _linha
    pair = [_linha(V, 60.0), _linha(REV, 60.0, en_truncation_risk=True)]
    assert myp_aggregate._confirmada_vale(*pair[::-1 if inverte else 1]).match_status == REV


@pytest.mark.parametrize("modulo", ["myp_summary", "myp_dbz_summary", "myp_op_summary"])
def test_texto_do_vendedor_nao_vira_link_html_nem_celula(modulo):
    falso = "Foil [oferta](http://golpe.example) <img src=x> `c` | WWW.golpe.example a@golpe.example"
    saida = __import__(modulo).md_cell(falso).replace("\\|", "")   # "|" sai escapado
    assert not any(x in saida for x in ("](", "://", "<", "`", "|", "@")) and "www." not in saida.lower(), saida
