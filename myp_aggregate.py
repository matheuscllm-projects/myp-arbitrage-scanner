"""Aggregate múltiplos chunks de myp_arbitrage_scanner.py em um único XLSX.

Usado pelo GH Actions matrix job: cada chunk gera um xlsx parcial, depois
este script merge tudo em um relatório consolidado idêntico ao que um run
single-thread produziria.

⚠️ O `--threshold` (FRAÇÃO) classifica/colore as sheets do consolidado e é
gravado como "Margin Threshold" no XLSX (que o `myp_summary.py` lê como piso de
deal). Default = 0.30 (= o threshold canônico do scanner, 30%); v5.19.1 corrigiu
o default legado 0.25 que reclassificava o consolidado num piso MAIS FROUXO que
um run single-thread (cartas 25–30% vazavam pro balde "limpos ≥30%"). Os
workflows já passam `--threshold` explícito; o default importa pro uso manual.

Reconstrói objetos CardData a partir das rows da sheet "All EN Cards" de
cada chunk, dedupe por product_url (chunks são interleaved então em teoria
não deveria haver duplicata, mas defensivo), e re-invoca generate_xlsx pra
preservar formatação exata.

Uso:
    python myp_aggregate.py chunk_*.xlsx -o myp_arbitrage_FULL.xlsx
"""
from __future__ import annotations

import argparse
import glob
import logging
import sys
from datetime import datetime
from pathlib import Path

# UTF-8 stdout obrigatório no Windows (emoji nas sheets).
# `sys.stdout.encoding` pode ser None quando stdout é redirecionado/pipe →
# guarda `(... or "")` evita AttributeError na importação (paridade com
# drift_check.py e test_v5_8_offline.py).
if (sys.stdout.encoding or "").lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

from openpyxl import load_workbook

# Reusa CardData + generate_xlsx do scanner (single source of truth)
from myp_arbitrage_scanner import CardData, card_doubts, generate_xlsx, read_status, write_status
from myp_summary import SEM_ORDEM
import finish_rule
from margin import COL_MARGEM, COL_ROI, require_new_margin

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%H:%M:%S',
)
log = logging.getLogger(__name__)


def card_from_row(headers: list[str], row: tuple) -> CardData | None:
    """Reconstrói CardData a partir de uma row de 'All EN Cards' sheet."""
    rec = dict(zip(headers, row))
    name = rec.get("Card Name")
    if not name:
        return None
    card = CardData()
    card.name = name
    card.edition = rec.get("Edition") or ""
    card.rarity = rec.get("Rarity") or ""
    card.myp_lowest_en_nm = rec.get("MYP EN NM (R$)")
    card.tcg_player_price = rec.get("TCG Player (R$)")
    # v5.11.1 (2026-06-09): preservar preço real em USD entre chunks pra a
    # tabela de ENTREGA (myp_summary.py). .get() → None em chunks antigos.
    card.tcg_real_usd = rec.get("TCG US$")
    # v5.14 (2026-06-20): preservar a FONTE do preço entre chunks/round-trips
    # (real pokemontcg.io/tcgcsv vs fallback .estat-tcg). É o sinal de
    # honestidade do output. Chunks antigos não têm a coluna "TCG Source" →
    # infere pela presença de "TCG US$" (real só era populado no caminho real),
    # mantendo o comportamento legado sem mascarar fallback como real.
    #
    # v5.15.1 (2026-06-22) BUG FIX: a célula "TCG Source" guarda o RÓTULO LEGÍVEL
    # que generate_xlsx escreve ("real (tcgcsv)", "real (pokemontcg.io)",
    # "fallback (.estat-tcg)") — NÃO o token interno (`tcgcsv`/`pokemontcg.io`/
    # `myp_estat`). O parser antigo só reconhecia a substring "pokemontcg", então
    # TODO chunk via tcgcsv (a fonte do CI desde v5.15) caía em "myp_estat" →
    # o consolidado mostrava 0 real / 100% fallback mesmo com 537 cards REAIS
    # gravados pelos chunks. Aqui reconstruímos o token interno do rótulo (inverso
    # de _REAL_SOURCES de generate_xlsx): tcgcsv e pokemontcg.io são REAIS e
    # preservados; só "fallback" (ou rótulo desconhecido) vira myp_estat.
    # Honestidade dura: real só permanece real; fallback continua fallback.
    _src = rec.get("TCG Source")
    if _src:
        _src_lc = str(_src).lower()
        if "tcgcsv" in _src_lc:
            card.tcg_source = "tcgcsv"
        elif "pokemontcg" in _src_lc:
            card.tcg_source = "pokemontcg.io"
        else:
            card.tcg_source = "myp_estat"
    else:
        # Chunk legado sem a coluna "TCG Source": real só era populado no caminho
        # real (com USD), então infere pela presença de "TCG US$".
        card.tcg_source = "pokemontcg.io" if card.tcg_real_usd not in (None, "", "—") else "myp_estat"
    # v5.8 (2026-05-16): preservar sanity-check fields entre chunks. Aggregate
    # estava strip-ando tcg_suspect → consolidated XLSX volta a mostrar Jirachi
    # como deal #1. .get() retorna None se chunk antigo não tem essas colunas.
    card.myp_last_sale_brl = rec.get("MYP Last Sale (R$)")
    card.tcg_suspect = bool(rec.get("⚠️ TCG Suspect"))
    card.margin_pct = rec.get(COL_MARGEM)
    card.roi_pct = rec.get(COL_ROI)
    # Diff é calculado em generate_xlsx, não precisamos preservar
    card.en_nm_sellers = rec.get("NM Sellers") or 0
    card.en_truncation_risk = bool(rec.get("⚠️ EN Trunc"))
    # v5.8.3 (2026-05-18): preservar flag de single-seller risk entre chunks
    card.single_en_seller_risk = bool(rec.get("⚠️ Single Seller"))
    # v5.8.5 (2026-05-19): preservar flag de oversized-collector-risk entre
    # chunks. Chunks antigos sem essa coluna retornam None → False.
    card.oversized_collector_risk = bool(rec.get("⚠️ COLLECTOR#"))
    card.product_url = rec.get("URL") or ""
    card.last_updated = rec.get("Updated") or ""
    # v5.20 (pendencias#10): identidade do produto TCG da referência. Sem isto o
    # consolidado perderia o "Match Status" → uma linha REVIEW (variante/
    # acabamento sem match único) voltaria ao balde limpo, e o link TCG cairia
    # no redirect por nº (versão base) em vez do produto exato. Chunks antigos
    # não têm as colunas → .get() None → defaults (caminho legado).
    card.myp_finish = rec.get("MYP Finish") or ""
    card.tcg_finish = rec.get("TCG Finish") or ""
    _pid = rec.get("TCG Product ID")
    try:
        card.tcg_product_id = int(_pid) if _pid not in (None, "") else None
    except (TypeError, ValueError):
        card.tcg_product_id = None
    card.tcg_product_name = rec.get("TCG Product Name") or ""
    card.match_status = rec.get("Match Status") or ""
    card.match_reason = rec.get("Match Reason") or ""
    # Sinais contra oferta falsa: sem isto a linha voltaria ao balde limpo.
    card.tcg_low_usd = rec.get("TCG Low US$")
    card.flag_lixo = bool(rec.get("⚠️ Possível Lixo"))
    card.flag_ref_volatil = bool(rec.get("⚠️ Ref Volátil"))
    # margin_brl: derived
    if card.tcg_player_price and card.myp_lowest_en_nm:
        card.margin_brl = card.tcg_player_price - card.myp_lowest_en_nm
    return card


def load_chunk_cards(xlsx_path: Path) -> list[CardData]:
    """Carrega todas as cards de um chunk XLSX."""
    cards: list[CardData] = []
    try:
        wb = load_workbook(xlsx_path, read_only=True, data_only=True)
    except Exception as e:
        log.warning(f"  Falha abrindo {xlsx_path}: {e} — pulando")
        return cards

    sheet_name = "All EN Cards"
    if sheet_name not in wb.sheetnames:
        log.warning(f"  {xlsx_path} sem sheet '{sheet_name}' (sheets: {wb.sheetnames}) — pulando")
        return cards

    try:
        ws = wb[sheet_name]
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return cards
        headers = list(rows[0])
        require_new_margin(headers)
        finish_rule.require_rule(headers, rows=rows[1:])
        for r in rows[1:]:
            card = card_from_row(headers, r)
            if card:
                cards.append(card)
        return cards
    finally:
        # read_only=True mantém o handle do arquivo aberto até .close()
        # explícito (no Windows isso trava unlink/reescrita do XLSX). Fecha
        # sempre — sem isso o enrich não consegue reescrever sobre o input.
        wb.close()


def _lido_em(ofertas: dict) -> datetime | None:
    """Hora da leitura pela coluna "Updated" (hora local, sem fuso); None se alguma não dá para saber."""
    horas = []
    for c in ofertas.values():
        v = c.last_updated
        if not isinstance(v, datetime):
            try:
                v = datetime.strptime(str(v).strip(), "%Y-%m-%d %H:%M")
            except ValueError:
                return None
        horas.append(v)
    return max(horas)


def _confirmada_vale(*cartas: CardData) -> CardData:
    """Mesma oferta e mesmo preço: a leitura com dúvida vence a limpa; entre iguais, a com mais
    dúvidas, para o resultado não depender da ordem dos arquivos."""
    ordem = ("REVIEW", "", "VERIFIED")
    return min(cartas, key=lambda c: (-len(card_doubts(c)),
                                      ordem.index(c.match_status) if c.match_status in ordem else 0, repr(c)))


def _juntar(leituras: list[dict]) -> dict:
    """Todas as leituras (preço do MYP → carta) da mesma oferta, uma por arquivo, decididas de uma vez."""
    if len(leituras) == 1:
        return leituras[0]
    horas = [_lido_em(o) for o in leituras]
    ordenado = None not in horas and len(set(horas)) == len(horas)
    base = [leituras[horas.index(max(horas))]] if ordenado else leituras   # entre limpas vale a mais nova
    duvidas = [(p, c) for o in leituras for p, c in o.items() if card_doubts(c)]   # a dúvida vence sempre

    def par(p, c):   # os dois preços; em USD quando há, para o câmbio não virar diferença
        ref = c.tcg_real_usd or c.tcg_player_price
        return p, round(ref, 2) if isinstance(ref, (int, float)) else ref

    discordam = not ordenado and len({frozenset(par(p, c) for p, c in o.items()) for o in leituras}) > 1
    juntas, atuais = {}, {p for o in base for p in o}
    for p in dict.fromkeys(p for o in base for p in o):
        ruins = [c for q, c in duvidas if q == p]
        card = juntas[p] = _confirmada_vale(*(ruins or [o[p] for o in base if p in o]))
        outra = [c for q, c in duvidas if q not in atuais and c.myp_finish == card.myp_finish]
        if not ruins and outra:
            card.match_reason = "; ".join(filter(None, (
                "outra leitura da mesma oferta ficou em dúvida: " + "; ".join(card_doubts(outra[0])),
                card.match_reason)))
            card.match_status = "REVIEW"
    acabamentos = {c.myp_finish for c in juntas.values()}
    for q, c in duvidas:   # dúvida de um acabamento que a leitura mais nova não trouxe: não some
        if q not in juntas and c.myp_finish not in acabamentos:
            juntas[q] = c
    if discordam:
        for c in juntas.values():
            antigo = "" if c.match_reason.startswith(SEM_ORDEM) else c.match_reason
            c.match_status, c.match_reason = "REVIEW", "; ".join(filter(None, (SEM_ORDEM, antigo)))
    return juntas


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Aggregate múltiplos chunks XLSX em um único relatório MYP",
    )
    parser.add_argument("inputs", nargs="+",
                        help="Caminhos dos XLSX de chunks (aceita glob: chunk_*.xlsx)")
    parser.add_argument("-o", "--output", required=True,
                        help="Caminho do XLSX consolidado")
    parser.add_argument("--threshold", type=float, default=0.30,
                        help="Margem mínima como FRAÇÃO (default 0.30 = 30%%, "
                             "= o threshold canônico do scanner) — classifica/"
                             "formata as sheets do consolidado")
    args = parser.parse_args()

    # Expand globs (Windows shell não expande)
    paths: list[Path] = []
    for p in args.inputs:
        matches = glob.glob(p)
        if matches:
            paths.extend(Path(m) for m in matches)
        else:
            # Não é glob ou não casou — tratar como path literal
            paths.append(Path(p))

    if not paths:
        log.error("Nenhum chunk XLSX encontrado.")
        return 1

    log.info(f"Aggregating {len(paths)} chunks:")
    for p in paths:
        log.info(f"  • {p}")

    chunks: list[list[CardData]] = []
    worst = "incomplete"
    problems: list[str] = []   # chunk parcial/ilegível → aviso na entrega
    for p in paths:
        st = read_status(p)
        if st:
            if st.get("status") in ("partial", "failed") and worst != "failed":
                worst = st["status"]
            problems += [f"{p.name}: {w}" for w in
                         (st.get("warnings") or [st.get("reason") or "coleta incompleta"])]
        try:
            chunk_cards = load_chunk_cards(p)
        except ValueError as e:  # chunk em formato antigo: recusa explícita, sem traceback
            log.error(f"Chunk recusado: {p} — {e}")
            return 1
        log.info(f"  {p.name}: {len(chunk_cards)} cards")
        if not chunk_cards:
            problems.append(f"{p.name}: sem nenhuma carta (ausente, ilegível ou vazio)")
        chunks.append(chunk_cards)

    # Dedupe por product_url (defensivo — interleaved chunks NÃO deveriam
    # gerar duplicatas, mas se o operador rodar 2 chunks que se sobrepõem
    # acidentalmente, evita inflar o relatório).
    # Identidade da oferta: página, produto e acabamento anunciado. Status e preço
    # não entram: dentro de um arquivo, preços diferentes são ofertas diferentes;
    # entre arquivos é releitura (ver `_juntar`). O XLSX não guarda vendedor nem
    # link da oferta: duas ofertas iguais em tudo e no preço saem como uma.
    def page(c):
        return c.product_url or f"{c.name}|{c.edition}"

    leituras: dict[tuple, list] = {}
    for chunk_cards in chunks:
        rows: dict[tuple, dict] = {}
        for c in chunk_cards:
            key = (page(c), c.tcg_product_id, c.myp_finish or c.tcg_finish)
            found = rows.setdefault(key, {})
            price = c.myp_lowest_en_nm
            found[price] = _confirmada_vale(found[price], c) if price in found else c
        for key, found in rows.items():
            leituras.setdefault(key, []).append(found)
    # antes de juntar, que rebaixa as cartas no lugar
    confirmed = {page(c) for vistas in leituras.values() for o in vistas for c in o.values()
                 if c.match_status == "VERIFIED"}
    best = {key: _juntar(vistas) for key, vistas in leituras.items()}

    # mesma página lida em dois arquivos com acabamentos diferentes: não há como saber qual vale
    vistos: dict = {}
    for chunk_cards in chunks:
        no_arquivo: dict = {}
        for c in chunk_cards:
            no_arquivo.setdefault(page(c), set()).add((c.tcg_product_id, c.myp_finish or c.tcg_finish))
        for pagina, acabamentos in no_arquivo.items():
            vistos.setdefault(pagina, set()).add(frozenset(acabamentos))
    for found in best.values():
        for c in found.values():
            if len(vistos[page(c)]) > 1:
                c.match_status, c.match_reason = "REVIEW", "; ".join(filter(None, (
                    "leituras da mesma página com acabamentos diferentes", c.match_reason)))
    for found in best.values():
        # sem status (com ou sem identidade TCG) na página que tem a confirmada:
        # não pode sair como negócio limpo
        for c in found.values():
            if not c.match_status and page(c) in confirmed:
                c.match_status = "REVIEW"
                c.match_reason = ("versão não confirmada: outra oferta da mesma "
                                  "carta tem a versão confirmada")
    deduped = [c for found in best.values() for c in found.values()]
    duplicates = sum(map(len, chunks)) - len(deduped)

    if duplicates:
        log.warning(f"  {duplicates} duplicates removidas (mesma product_url ou name+edition)")

    log.info(f"Total: {len(deduped)} cards únicos consolidados")

    if not deduped:
        log.error("Zero cards após aggregação — não há nada pra gerar XLSX.")
        return 1

    generate_xlsx(deduped, args.output, args.threshold)
    write_status(args.output, problems, status=worst)
    log.info(f"OK consolidated XLSX: {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
