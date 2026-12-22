"""Reference price cells for the canonical chat delivery; no network calls."""
from urllib.parse import quote, urlsplit

def reference_price(label, url):
    text = str(label if label is not None else '—')
    if text.strip() in {'', '—', '-', 'pendente', 'None', 'nan'}:
        return text or '—'
    try:
        parsed = urlsplit(str(url or ''))
        valid = parsed.scheme in {'http', 'https'} and bool(parsed.hostname)
    except ValueError:
        valid = False
    if not valid:
        return text + ' (sem link de referência)'
    return '[' + text + '](' + quote(str(url), safe='%/?&=:+,*') + ')'


def status_banner(xlsx_path):
    """Linhas de aviso p/ o topo da entrega a partir de `<xlsx>.status.json`.

    A coleta interrompida grava um XLSX parcial; sem este aviso ele era entregue
    como se fosse o scan inteiro."""
    import json
    from pathlib import Path
    path = Path(str(xlsx_path) + '.status.json')
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        status = data.get('status')
        reasons = data.get('warnings') or [data.get('reason') or 'motivo não informado']
    except (OSError, ValueError, AttributeError):
        status, reasons = 'incomplete', ['arquivo de status da coleta ilegível']
    title = {'partial': '🛑 **COLETA PARCIAL — o scan foi interrompido; faltam cartas.**',
             'failed': '🛑 **A ÚLTIMA COLETA FALHOU — não use estes preços como atuais.**',
             }.get(status, '⚠️ **Coleta com ressalvas — parte do que foi pedido não foi lida.**')
    clean = [str(r).replace('\r', ' ').replace('\n', ' ') for r in reasons]
    return ['> ' + title, *('> - ' + r for r in clean), '']
