"""Acabamento e versão: limpa ou "a conferir". Fonte ÚNICA dos três jogos (Pokémon, Dragon Ball e One Piece).

Regra de 24/12/2026 (na dúvida, a oferta sai do cálculo): só sai limpa a oferta cujo rótulo é exatamente um
dos conhecidos, aponta um único acabamento do produto (com ou sem preço no dia), não traz termo de versão
que o produto casado não tenha, e não é a versão mais cara da mesma carta."""
from __future__ import annotations

import re
import unicodedata

from palavra_que_sobra import _YEAR, finishes, leftover, words

FOIL_DOUBT = "Foil com mais de um acabamento possível"
NO_LABEL_DOUBT = "sem rótulo, mais de um acabamento possível"
NORMAL_DOUBT = "rótulo Normal, mais de um acabamento possível"   # contado à parte: pode afrouxar sozinho
REVERSE_DEARER = "Reverse mais cara: conferir à mão"
VERSION_DEARER = "versão mais cara que a mais barata da mesma carta: só na lista à parte até medir na amostra real"


def fold(text) -> str:
    """Minúsculas, sem acento, pontuação vira espaço."""
    t = unicodedata.normalize("NFKD", str(text or ""))
    t = "".join(c for c in t if not unicodedata.combining(c)).casefold()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


# Rótulo do vendedor (dobrado) -> tipo. Só o rótulo EXATO confirma; qualquer outro vai a conferir.
LABELS = {**dict.fromkeys(("", "normal", "regular", "comum", "padrao", "non foil", "nonfoil", "nao foil",
                           "sem foil"), "padrao"),
          "foil": "foil", "reverse": "reverse", "reverse foil": "reverse",
          "holo": "holo", "holo foil": "holo", "holofoil": "holo", "full art": "holo"}

# Reverse e 1ª edição viriam ditas no rótulo (Diretor, 24/12).
PREDICATES = {
    "padrao": lambda s: "reverse" not in s and "1st edition" not in s,
    "foil": lambda s: "foil" in s and not s.startswith("non"),
    "reverse": lambda s: "reverse" in s,
    "holo": lambda s: ("holofoil" in s and "reverse" not in s) or s == "foil",
}

# A referência é o preço do TCGplayer; o scanner não confere vendas recentes (mesmo texto da Liga).
NO_SALES_CHECK = "Preço de referência sem checagem de vendas recentes"

# O que é versão quem decide é `palavra_que_sobra` (palavra que só um lado tem); aqui só o que é neutro no MYP.
# shortcut: nome traduzido sem o nome em inglês no título sobra inteiro e vai a conferir.
NEUTRO = "comum padrao regular normal sem foil ingles nm quase nova"


def _canon(text) -> str:
    return re.sub(r"(?i)\b(alternate art|alt art)\b", "parallel", str(text or ""))


# Rede SÓ para nome traduzido: o resto do nome em português não dá para comparar com o produto em inglês, então os
# termos conhecidos são procurados nele. Limite: palavra nova, fora desta lista, num nome traduzido passa.
_TERM_RE = re.compile(
    r"\b(cosmos|cracked ice|stamp|master ball|poke ball|energy symbol|prize pack|staff|winner|finalist|judge|"
    r"prerelease|parallel|manga|jumbo|oversize|shadowless|league|exclusive|mirror|altered|error|misprint|"
    r"1st edition|gold|box topper|championships?|anniversary|galaxy|spr|wanted poster|metal card)\b")
_SAME = ((r"\b(alternate art|alt art)\b", "parallel"), (r"\bstamped\b", "stamp"),
         (r"\bmasterball\b|\bbola mestre\b", "master ball"), (r"\bpokeball\b", "poke ball"),
         (r"\b(first edition|1a edicao|1st ed|1a ed)\b", "1st edition"), (r"\bpre release\b", "prerelease"),
         (r"\boversized\b", "oversize"))
_FRACTION = re.compile(r"\b[A-Za-z]{0,3}\d+\s*/\s*[A-Za-z]{0,3}\d+\b")   # "199/2021" é número de carta, não ano
_NUMBER = re.compile(r"\(?\b[A-Z]{0,3}\d+\s*/\s*[A-Z]{0,3}\d+\b\)?|\(?\b[A-Z]+\d*-\d+[a-z]?\b\)?|\s-\s")


def _terms(text) -> list[str]:
    t = fold(text)
    for pattern, word in _SAME:
        t = re.sub(pattern, word, t)
    return _TERM_RE.findall(t)


def offer_words(pt, en) -> str:
    """O que comparar, palavra a palavra, com o produto (nome em inglês). Se o nome em inglês está dentro do
    português (nome de Pokémon é igual), vale o português INTEIRO. Nome traduzido: o inglês, os "(...)" do
    português, o que vem depois do número ou de " - " e os termos conhecidos do resto."""
    pt, en = str(pt or ""), str(en or "")
    if not en or set(words(en)) <= set(words(pt)):
        return pt or en
    cut = _NUMBER.search(pt)
    head, tail = (pt[:cut.start()], pt[cut.end():]) if cut else (pt, "")
    text = " ".join([en, *re.findall(r"\([^()]*\)", head), tail])
    return " ".join([text, *(t for t in _terms(head) if t not in _terms(text))])


def _qualifiers(title, product_name) -> set[str]:
    """"(...)" do título que o produto casado não tem (número e código não são versão)."""
    have = f" {_canon(product_name)} "
    found = {_canon(q) for q in re.findall(r"\(([^()]*)\)", str(title or ""))
             if not re.fullmatch(r"\s*[A-Za-z]{0,6}\d{0,3}-?\d+\s*(/\s*[A-Za-z]{0,3}\d+)?\s*", q)}
    return {q for q in found if q and f" {q} " not in have}


def _base(name) -> str:
    """Nome da carta sem qualificador nem número: o que as versões têm em comum."""
    t = re.sub(r"\([^)]*\)", " ", str(name or ""))
    t = re.sub(r"\s-\s+[A-Z0-9]*-?\d+(?:/\d+)?\b.*$", " ", t)
    return fold(t)


def check(labels, title: str, product_name: str, subs, priced: dict, siblings=(),
          by_name: bool = False, offer: str | None = None, neutral: str = "",
          unique: bool = False) -> tuple[str, list[str]]:
    """(subtipo da referência, motivos). Motivos vazios = oferta limpa; subtipo "" = nenhum com preço.

    `labels`: rótulos do vendedor na oferta mais barata (None = sem a célula); `subs`: TODOS os acabamentos
    do produto; `priced`: {acabamento: preço}; `siblings`: [(nome, menor preço | None)] dos outros do mesmo
    número, no mesmo escopo do casamento; `by_name`: casamento pelo nome (DBZ e One Piece), em que "Alternate Art"
    é o "Parallel" do TCGplayer; `offer`: texto a comparar palavra a palavra (padrão: o título); `neutral`: edição,
    número e código; `unique`: o número completo bate e nenhum outro produto da edição o tem."""
    labels = list(labels or [])
    said = [lab for lab in labels if lab is not None]
    reasons: list[str] = []

    # Rótulo que só tem símbolo ou escrita não latina não é "vazio".
    def known(lab):
        return fold(lab) in LABELS and (bool(fold(lab)) or not str(lab).strip())
    unknown = sorted({str(lab).strip() for lab in said if not known(lab)})
    if unknown:
        reasons.append("rótulo de acabamento desconhecido: '" + "', '".join(unknown) + "'")
    texto = " ".join([offer if offer is not None else str(title or ""), *map(str, said)])
    produto = re.sub(r"\s-\s+[A-Z]*\d+[A-Z]?(?:/[A-Z]*\d+)?(?=\s|$)", "", str(product_name or ""))   # número
    if by_name:
        texto, produto = _canon(texto), _canon(produto)
    so_oferta, so_produto = leftover(texto, produto, f"{NEUTRO} {neutral}", only_product=unique)
    # ano só no anúncio (a função comum o dá como neutro; no MYP é dúvida), fora o da edição, do código e do número
    anos = {w for w in words(_FRACTION.sub(" ", texto)) if _YEAR.fullmatch(w)} - set(words(f"{produto} {neutral}"))
    so_oferta = sorted({*so_oferta, *anos})
    if so_oferta:
        reasons.append("termo de versão sem preço próprio: " + ", ".join(so_oferta))
    if so_produto:
        reasons.append("o produto é uma versão que a oferta não diz: " + ", ".join(so_produto))
    kinds = {LABELS[fold(lab)] for lab in said if known(lab) and fold(lab)}
    name = finishes(title)
    in_title = set()
    if name & {"nonholo", "nonreverse"}:
        in_title.add("padrao")
    elif "reverse" in name:
        in_title.add("reverse")
    elif "holo" in name:
        in_title.add("foil" if re.search(r"\bfoil\b", fold(title)) else "holo")
    # célula vazia não afirma nada: vale o que o título disser; sem dizer nada, o padrão
    named = [PREDICATES[k] for k in kinds]
    against = [PREDICATES[k] for k in in_title]
    if named and against and not any(any(p(s.lower()) for p in named) and any(p(s.lower()) for p in against)
                                     and not ("padrao" in in_title and "foil" in s.lower()) for s in subs or priced):
        reasons.append("rótulo e título se contradizem no acabamento")
    if not in_title and any(not str(lab).strip() for lab in said):
        kinds.add("padrao")
    kinds |= in_title

    priced = {s: v for s, v in (priced or {}).items() if v is not None and v > 0}
    todos = set(subs or ()) | set(priced)
    if unknown or not kinds:
        possible = todos
    else:
        possible = {s for s in todos if any(PREDICATES[k](s.lower()) for k in kinds)}
        if not possible and kinds == {"padrao"} and len(todos) == 1:
            possible = todos                                   # produto de acabamento único
    if "nonholo" in name:                              # o título nega o foil: não escolhe o subtipo Foil
        possible = {s for s in possible if "foil" not in s.lower()}
    shown = "/".join(str(lab).strip() or "(vazio)" for lab in said) or "(sem célula)"
    if any(s == "?" or s.startswith("_") for s in todos):
        reasons.append("TCGplayer não diz o nome do acabamento")
    if not possible:
        if not unknown:
            reasons.append(f"acabamento '{shown}' não existe neste produto ({'/'.join(sorted(todos))})")
    elif len(possible) > 1:
        dito = bool(said) and all(fold(lab) for lab in said)
        tipo = FOIL_DOUBT if "foil" in kinds else NORMAL_DOUBT if dito else NO_LABEL_DOUBT
        reasons.append(f"{tipo} ({'/'.join(sorted(possible))}); ref = menor preço")

    pool = {s: v for s, v in priced.items() if s in possible}
    if possible and priced and not pool:
        reasons.append(f"acabamento da oferta sem preço no dia ({'/'.join(sorted(possible))}); ref = outro acabamento")
    pool = pool or priced
    if not pool:
        return "", reasons
    sub = min(pool, key=pool.get)
    base = _base(product_name)
    # piso: o menor preço entre todos os acabamentos do produto e as outras versões da mesma carta
    own = fold(product_name)
    same = [(n, p) for n, p in siblings if _base(n) == base or own.startswith(fold(n) + " ")]
    if any(p is None and not _qualifiers(n, "") for n, p in same):
        reasons.append("versão comum da mesma carta sem preço no dia: não dá para comparar")
    if pool[sub] > min([*priced.values(), *(p for _n, p in same if p is not None)]):
        reasons.append(REVERSE_DEARER if "reverse" in sub.lower() else VERSION_DEARER)
    elif sub != "Normal" and "Normal" in set(subs or ()) - set(priced):
        reasons.append("a versão Normal não tem preço no dia: não dá para comparar")
    return sub, reasons


def check_entry(labels, title: str, entry: dict, indexes, neutral: str = "", offer: str | None = None) -> tuple[str, list[str]]:
    """`check` para o índice do Dragon Ball e do One Piece. Irmãos: mesmo grupo e número (starter deck
    reimprime o código com preço próprio); versão qualificada também se compara com os outros grupos."""
    qualified = bool(_qualifiers(entry["name"], ""))
    key = entry.get("code") or entry.get("number")
    iguais = [e for ix in indexes for group in (ix.get("by_group") or {}).values() for e in group
              if e is not entry and (e.get("code") or e.get("number")) == key and e["cat"] == entry.get("cat")]
    siblings = [(e["name"], min(e["prices"].values()) if e["prices"] else None)
                for e in iguais if qualified or e["group_id"] == entry.get("group_id")]
    return check(labels, title, entry["name"], entry.get("subs", ()), entry["prices"], siblings, by_name=True,
                 neutral=f"{neutral} {entry.get('number') or ''} {entry.get('code') or ''}", offer=offer,
                 unique=not any(e["group_id"] == entry.get("group_id") for e in iguais))


# Planilha gravada por outra regra não diz se a linha passou por esta: refaça o scan (o arquivo fica).
RULE_COLUMN, RULE = "Regra de versão", "r10"


def require_rule(headers, strict: bool = False, rows=()) -> None:
    """`rows`: linhas consumidas; cada uma precisa ter sido gravada por esta regra."""
    hs = set(headers)
    if RULE_COLUMN in hs:
        i = list(headers).index(RULE_COLUMN)
        outras = {str(r[i]) for r in rows if any(v not in (None, "") for v in r) and r[i] != RULE}
        if outras:
            raise ValueError(f'planilha com linha de outra regra de versão ({", ".join(sorted(outras))}): '
                             "refaça o scan. O arquivo não foi alterado.")
    if RULE_COLUMN not in hs and (strict or hs & {"Match Status", "Subtipo", "A conferir"}):
        raise ValueError(
            f'planilha gravada antes da regra de versão atual (sem a coluna "{RULE_COLUMN}"): refaça o scan. '
            "O arquivo não foi alterado.")
