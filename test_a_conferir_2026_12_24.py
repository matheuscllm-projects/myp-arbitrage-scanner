"""Na dúvida, a oferta sai do cálculo de arbitragem (dono, 24/12/2026): sem margem, ROI nem diferença, fora de
deals, Top N e totais, só na lista "A conferir". Offline."""
import pytest
from openpyxl import load_workbook

import myp_dbz_scanner as D
import myp_op_scanner as O
import myp_summary
from margin import COL_MARGEM, COL_ROI
from myp_arbitrage_scanner import generate_xlsx
from test_precos_rodada_b import R, V, _agrega, _linha
from test_revisao_2026_12_22 import _summary


def _c(nome, status=V, preco=60.0, margem=0.5, **kw):
    return _linha(status, preco, name=f"{nome} (001/100)", product_url=f"https://x/{nome}", margin_pct=margem,
                  match_reason="motivo", **kw)


def _conjunto():
    """3 aprovadas (uma com 1 vendedor só), 1 reprovada, 8 a conferir (uma com duas dúvidas e a maior margem de todas)."""
    return [_c("Aprovada", margem=0.55), _c("Outra", margem=0.40), _c("Reprovada", margem=0.05),
            _c("Review", R, margem=0.60), _c("Reserva", tcg_source="myp_estat", tcg_real_usd=None),
            _c("Suspeita", tcg_suspect=True), _c("Lixo", flag_lixo=True), _c("Volatil", flag_ref_volatil=True),
            _c("Cortada", en_truncation_risk=True), _c("Dupla", single_en_seller_risk=True, en_truncation_risk=True),
            _c("Sozinha", margem=0.45, single_en_seller_risk=True),
            _c("Maior", R, margem=0.99, flag_lixo=True)]


DUVIDAS = ["Review", "Reserva", "Suspeita", "Lixo", "Volatil", "Cortada", "Dupla", "Maior"]
APROVADAS = ["Aprovada", "Sozinha", "Outra"]


def _nomes(ws):
    return [r[0].split(" (")[0] for r in ws.iter_rows(min_row=2, values_only=True) if r[0]]


def _confere(xlsx, tmp_path):
    wb = load_workbook(xlsx)
    assert _nomes(wb["🔥 Deals"]) == APROVADAS
    assert _nomes(wb["🏆 Top 50 Margin"]) == APROVADAS   # a de régua fica fora do ranking
    assert _nomes(wb["A conferir"]) == DUVIDAS
    assert "🚨 Validate Manually" not in wb.sheetnames and "🚨 TCG Suspect" not in wb.sheetnames
    todas = wb["All EN Cards"]
    assert _nomes(todas) == APROVADAS + ["Reprovada"] + DUVIDAS
    cab = [c.value for c in todas[1]]
    for linha in todas.iter_rows(min_row=2, values_only=True):
        rec = dict(zip(cab, linha))
        vazio = [rec[k] in (None, "") for k in (COL_MARGEM, COL_ROI, "Diff (R$)")]
        assert vazio == [rec["Card Name"].split(" (")[0] in DUVIDAS] * 3, rec["Card Name"]
        assert rec["MYP EN NM (R$)"] == 60.0 and rec["TCG Player (R$)"] == 120.0
    resumo = {r[0]: r[1] for r in wb["Summary"].iter_rows(values_only=True) if r[0]}
    assert (resumo["Deals Found (clean)"], resumo["A conferir"]) == (3, 8)
    assert [r[0].value for r in wb["Summary"].iter_rows(min_row=11) if r[0].value] == [
        "Aprovada (001/100)", "Sozinha (001/100)", "Outra (001/100)"]
    motivos = {r[0].value: r[1].value for r in wb["Summary"].iter_rows(min_col=4, max_col=5) if r[0].value}
    assert motivos.pop("A conferir por motivo") is None and sum(motivos.values()) == 8
    md = _summary(xlsx, tmp_path)
    assert "**Limpos (preço real):** 3" in md and "**A conferir (fora do cálculo):** 8" in md
    limpos, conferir = md.split("## ⚠️ A conferir")
    assert all(n not in limpos for n in DUVIDAS) and all(n in conferir for n in DUVIDAS)
    assert "%" not in conferir.split("| # |")[1].replace("%2", "")   # sem margem nem ROI na lista
    assert sum(int(x.rsplit(": ", 1)[1]) for x in conferir.split("Por motivo: ")[1].split("\n")[0].split(" · ")) == 8


def test_linha_em_duvida_sai_de_toda_conta_e_fica_na_lista(monkeypatch, tmp_path):
    direto = tmp_path / "direto.xlsx"
    generate_xlsx(_conjunto(), str(direto), 0.30)
    _confere(direto, tmp_path)
    for n in (1, 2):
        _agrega(monkeypatch, tmp_path, *[_conjunto() for _ in range(n)])
        _confere(tmp_path / "full.xlsx", tmp_path)


def test_planilha_antiga_com_margem_na_duvida_tambem_sai_da_conta(tmp_path):
    """Sem a coluna "A conferir" o resumo calcula o motivo pela mesma função."""
    xlsx = tmp_path / "x.xlsx"
    generate_xlsx(_conjunto(), str(xlsx), 0.30)
    wb = load_workbook(xlsx)
    ws = wb["All EN Cards"]
    ws.delete_cols([c.value for c in ws[1]].index("A conferir") + 1)
    col = [c.value for c in ws[1]].index(COL_MARGEM) + 1
    for i in range(2, ws.max_row + 1):
        ws.cell(row=i, column=col, value=ws.cell(row=i, column=col).value or 0.9)
    wb.save(xlsx)
    md = _summary(xlsx, tmp_path)
    assert "**Limpos (preço real):** 3" in md and "**A conferir (fora do cálculo):** 8" in md


def test_motivo_nasce_num_lugar_so():
    assert myp_summary.doubt_reasons({"TCG Source": "real (tcgcsv)", "Match Status": "VERIFIED"}) == []
    um = {"TCG Source": "real (tcgcsv)", "Match Status": "VERIFIED", "⚠️ Single Seller": "⚠️ 1 SELLER"}
    assert myp_summary.is_clean(um)
    for junto in ({"⚠️ EN Trunc": "x"}, {"⚠️ TCG Suspect": "x"}, {"⚠️ COLLECTOR#": "x"}):
        motivos = myp_summary.doubt_reasons({**um, **junto})
        assert len(motivos) == 2 and motivos[1].startswith("só 1 vendedor"), motivos


def _dbz(mod, nome, margem, **kw):
    cls = mod.DbzCardData if mod is D else mod.OpCardData
    return cls(name=nome, en_name=nome, code="FB01-001", edition="E", myp_lowest_en_nm=60.0, en_nm_sellers=3,
               tcg_usd=20.0, tcg_brl=120.0, tcg_source="tcgcsv", margin_pct=margem, margin_brl=60.0, roi_pct=1.0,
               product_url=f"https://x/{nome}", **kw)


@pytest.mark.parametrize("mod,gravar,resumo", [(D, D.generate_dbz_xlsx, "myp_dbz_summary"),
                                               (O, O.generate_op_xlsx, "myp_op_summary")])
def test_dbz_e_op_fora_da_conta(tmp_path, mod, gravar, resumo):
    cards = [_dbz(mod, "Aprovada", 0.55), _dbz(mod, "Reprovada", 0.05), _dbz(mod, "Lixo", 0.99, flag_lixo=True),
             _dbz(mod, "Cortada", 0.60, en_truncation_risk=True),
             _dbz(mod, "Sozinha", 0.60, single_en_seller_risk=True, flag_ref_volatil=True),
             _dbz(mod, "UmSo", 0.60, single_en_seller_risk=True)]   # 1 vendedor sozinho: só aviso
    xlsx, md = tmp_path / "x.xlsx", tmp_path / "x.md"
    gravar(cards, [], str(xlsx), 0.30, 5.0)
    wb = load_workbook(xlsx)
    assert sorted(_nomes(wb["All EN Cards"])) == sorted(["Aprovada", "Reprovada", "Lixo", "Cortada", "Sozinha", "UmSo"])
    assert _nomes(wb["A conferir"]) == ["Lixo", "Cortada", "Sozinha"]
    cab = [c.value for c in wb["A conferir"][1]]
    for linha in wb["A conferir"].iter_rows(min_row=2, values_only=True):
        rec = dict(zip(cab, linha))
        assert [rec[k] for k in (COL_MARGEM, COL_ROI, "Diff (R$)")] == [None] * 3 and rec["TCG Player (R$)"] == 120.0
    dados = {r[0]: r[1] for r in wb["Summary"].iter_rows(values_only=True) if r[0]}
    assert (dados["Deals Found"], dados["A conferir"]) == (2, 3)
    assert __import__(resumo).build_markdown(str(xlsx), str(md)) == 0
    text = md.read_text(encoding="utf-8")
    assert "**Deals (≥30%):** 2" in text and "**REVISAR:** 3" in text
    limpos, conferir = text.split("## 🚨 REVISAR")
    assert "Lixo" not in limpos and all(n in conferir for n in ("Lixo", "Cortada", "Sozinha")) and "UmSo" in limpos


def test_reserva_so_sai_quando_a_versao_nao_e_conferida(tmp_path):
    """Diretor, 24/12. A reserva do MYP (`.estat-tcg`) é o número da página, sem identificar a versão: sai mesmo
    quando o tcgcsv reconheceu o produto e não tinha preço. A outra fonte real
    (pokemontcg.io) pega o menor preço entre os acabamentos: sem versão conferida, também sai."""
    reserva = dict(tcg_source="myp_estat", tcg_real_usd=None)
    cards = [_c("SemStatus", "", **reserva), _c("ProdutoConfirmado", V, **reserva),
             _c("OutraFonte", "", tcg_source="pokemontcg.io"),
             _c("Conferida", V, tcg_source="tcgcsv")]
    xlsx = tmp_path / "x.xlsx"
    generate_xlsx(cards, str(xlsx), 0.30)
    wb = load_workbook(xlsx)
    assert _nomes(wb["🔥 Deals"]) == ["Conferida"]
    assert _nomes(wb["A conferir"]) == ["SemStatus", "ProdutoConfirmado", "OutraFonte"]
