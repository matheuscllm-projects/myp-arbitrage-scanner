"""Acabamento e versão: limpa ou "a conferir". Fonte ÚNICA dos três jogos (Pokémon, Dragon Ball e One Piece).

Regra de 24/12/2026 (na dúvida, a oferta sai do cálculo): só sai limpa a oferta cujo rótulo é exatamente um
dos conhecidos, aponta um único acabamento do produto (com ou sem preço no dia), não traz termo de versão
que o produto casado não tenha, e não é a versão mais cara da mesma carta."""
from __future__ import annotations

import re
import unicodedata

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

# Termo que muda a versão: vale se o produto casado não o tiver no nome.
# shortcut: lista fechada (nomes do tcgcsv guardados nos testes e no parecer); termo novo sem "(...)" passa,
# revisar quando houver o catálogo inteiro.
_TERM_RE = re.compile(
    r"\b(cosmos|cracked ice|stamp|master ball|poke ball|energy symbol|prize pack|staff|winner|finalist|judge|"
    r"prerelease|parallel|manga|jumbo|oversize|shadowless|league|exclusive|mirror|altered|error|misprint|"
    r"1st edition|gold|box topper|championships?|anniversary|galaxy|spr|wanted poster|metal card)\b")


# Mesma versão com dois nomes (MYP "Alternate Art" = TCGplayer "Parallel").
_SAME = ((r"\b(alternate art|alt art)\b", "parallel"), (r"\bstamped\b", "stamp"),
         (r"\bmasterball\b|\bbola mestre\b", "master ball"), (r"\bpokeball\b", "poke ball"),
         (r"\b(first edition|1a edicao|1st ed|1a ed)\b", "1st edition"), (r"\bpre release\b", "prerelease"),
         (r"\boversized\b", "oversize"))


def _canon(text) -> str:
    t = fold(text)
    for pattern, word in _SAME:
        t = re.sub(pattern, word, t)
    return t


def version_terms(*texts) -> set[str]:
    return {m for t in texts for m in _TERM_RE.findall(_canon(t))}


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
          by_name: bool = False) -> tuple[str, list[str]]:
    """(subtipo da referência, motivos). Motivos vazios = oferta limpa; subtipo "" = nenhum com preço.

    `labels`: rótulos do vendedor na oferta mais barata (None = sem a célula); `subs`: TODOS os acabamentos
    do produto; `priced`: {acabamento: preço}; `siblings`: [(nome, menor preço | None)] dos outros do mesmo
    número, no mesmo escopo do casamento; `by_name`: o produto foi casado pelo nome (DBZ e One Piece); sem isso,
    a versão "(...)" do produto também precisa vir da oferta."""
    labels = list(labels or [])
    said = [lab for lab in labels if lab is not None]
    reasons: list[str] = []

    # Rótulo que só tem símbolo ou escrita não latina não é "vazio".
    def known(lab):
        return fold(lab) in LABELS and (bool(fold(lab)) or not str(lab).strip())
    unknown = sorted({str(lab).strip() for lab in said if not known(lab)})
    if unknown:
        reasons.append("rótulo de acabamento desconhecido: '" + "', '".join(unknown) + "'")
    extra = version_terms(title, *said) - version_terms(product_name)
    # "#2.2" é um identificador inteiro, não o número da carta
    extra |= set(re.findall(r"#\s?\d+\.\d+", " ".join(map(str, [title, *said]))))
    extra |= {q for q in _qualifiers(title, product_name) if q not in LABELS and not any(t in q for t in extra)}
    if extra:
        reasons.append("termo de versão sem preço próprio: " + ", ".join(sorted(extra)))

    if not by_name:   # Pokémon casa por número: a versão do produto precisa vir da oferta
        offer = f" {_canon(' '.join([title or '', *map(str, said)]))} "
        unsaid = {q for q in _qualifiers(product_name, "") if f" {q} " not in offer}
        if unsaid:
            reasons.append("o produto é uma versão que a oferta não diz: " + ", ".join(sorted(unsaid)))
    kinds = {LABELS[fold(lab)] for lab in said if known(lab) and fold(lab)}
    name = fold(title)
    in_title = set()
    if re.search(r"\b(?:non|nao|sem) foil\b", name):
        in_title.add("padrao")
    elif re.search(r"\breverse\b", name):
        in_title.add("reverse")
    elif re.search(r"\b(?:holo|holofoil)\b", name):
        in_title.add("holo")
    elif re.search(r"\bfoil\b", name):
        in_title.add("foil")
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
    if re.search(r"\b(?:non|nao|sem) foil\b", name):   # o título nega o foil: não escolhe o subtipo Foil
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


def check_entry(labels, title: str, entry: dict, indexes) -> tuple[str, list[str]]:
    """`check` para o índice do Dragon Ball e do One Piece. Irmãos: mesmo grupo e número (starter deck
    reimprime o código com preço próprio); versão qualificada também se compara com os outros grupos."""
    qualified = bool(_qualifiers(entry["name"], ""))
    siblings = [(e["name"], min(e["prices"].values()) if e["prices"] else None)
                for ix in indexes for group in (ix.get("by_group") or {}).values() for e in group
                if e is not entry and e["number"] == entry.get("number") and e["cat"] == entry.get("cat")
                and (qualified or e["group_id"] == entry.get("group_id"))]
    return check(labels, title, entry["name"], entry.get("subs", ()), entry["prices"], siblings, by_name=True)


# Planilha gravada por outra regra não diz se a linha passou por esta: refaça o scan (o arquivo fica).
RULE_COLUMN, RULE = "Regra de versão", "r8"


def require_rule(headers, strict: bool = False) -> None:
    hs = set(headers)
    if RULE_COLUMN not in hs and (strict or hs & {"Match Status", "Subtipo", "A conferir"}):
        raise ValueError(
            f'planilha gravada antes da regra de versão atual (sem a coluna "{RULE_COLUMN}"): refaça o scan. '
            "O arquivo não foi alterado.")
