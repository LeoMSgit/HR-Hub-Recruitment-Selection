"""Idioma da interface (v0.32): seletor Português / English e função t() de tradução.

COMO TRADUZIR UM TEXTO
  ui.label(t('Novo candidato'))
  ui.notify(t('{n} candidato(s) incluído(s).', n=total))      # variáveis entre chaves
O texto em português é a própria chave. As traduções ficam em traducoes/en.py (dicionário EN).
Se não houver tradução, t() devolve o português (a tela nunca quebra).
Para ver o que falta traduzir:  python verificar_traducoes.py

O QUE NÃO SE TRADUZ
  Dados digitados pelos usuários e gravados no banco (vagas, nomes, notas, histórico, departamentos,
  listas configuráveis) ficam no idioma em que foram escritos. Datas ficam sempre em DD/MM/AAAA.

A troca passa pela rota /idioma/<código>?volta=<página>: grava a escolha e volta para a mesma página.
Onde a escolha fica guardada
  - app.storage.user['idioma']              -> sessão atual
  - app.storage.general['idioma_navegador'] -> por navegador (continua valendo depois de "Sair",
    porque o logout limpa app.storage.user).
"""
# flake8: noqa: F821
from urllib.parse import urlparse

from fastapi.responses import RedirectResponse
from nicegui import app, ui

try:
    from traducoes.en import EN
except Exception as _erro:  # noqa: BLE001
    print('Aviso: traducoes/en.py não carregou —', _erro)
    EN = {}

IDIOMA_PADRAO = 'pt-BR'

# Bandeiras em SVG fixo do próprio código (por isso sanitize=False é seguro).
# Emojis de bandeira não aparecem no Windows (viram as letras "BR"/"US").
_SVG_BR = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 14" width="22" height="15">'
           '<rect width="20" height="14" rx="2" fill="#009c3b"/>'
           '<path d="M10 1.6 18.2 7 10 12.4 1.8 7z" fill="#ffdf00"/>'
           '<circle cx="10" cy="7" r="3.2" fill="#002776"/>'
           '<path d="M6.9 6.3q3.3-.9 6.2.9" stroke="#fff" stroke-width=".6" fill="none"/></svg>')
_SVG_US = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 14" width="22" height="15">'
           '<rect width="20" height="14" fill="#fff"/>'
           + ''.join(f'<rect y="{i * 2.154:.3f}" width="20" height="1.077" fill="#b22234"/>' for i in range(7))
           + '<rect width="9" height="7.54" fill="#3c3b6e"/>'
           + ''.join(f'<circle cx="{1.2 + 1.65 * c:.2f}" cy="{1.1 + 1.35 * r:.2f}" r=".38" fill="#fff"/>'
                     for r in range(5) for c in range(5))
           + '</svg>')

IDIOMAS = {  # código -> (nome exibido, sigla, bandeira)
    'pt-BR': ('Português', 'PT', _SVG_BR),
    'en': ('English', 'EN', _SVG_US),
}


def _id_navegador():
    try:
        return app.storage.browser.get('id')
    except Exception:  # noqa: BLE001
        return None


def idioma_atual():
    """'pt-BR' ou 'en'. Ordem: sessão -> preferência do navegador -> padrão."""
    try:
        cod = app.storage.user.get('idioma')
    except Exception:  # noqa: BLE001
        cod = None
    if not cod:
        bid = _id_navegador()
        cod = (app.storage.general.get('idioma_navegador') or {}).get(bid) if bid else None
    return cod if cod in IDIOMAS else IDIOMA_PADRAO


def definir_idioma(cod):
    if cod not in IDIOMAS:
        return
    app.storage.user['idioma'] = cod
    bid = _id_navegador()
    if bid:
        prefs = dict(app.storage.general.get('idioma_navegador') or {})
        prefs[bid] = cod
        app.storage.general['idioma_navegador'] = prefs  # reatribui para o NiceGUI gravar


def t(texto, /, **valores):
    """Traduz o texto (escrito em português) para o idioma atual. Valores entram nos {campos}."""
    if idioma_atual() == 'en':
        texto = EN.get(texto) or texto
    if valores:
        try:
            return texto.format(**valores)
        except (KeyError, IndexError, ValueError):
            return texto
    return texto


@ui.page('/idioma/{cod}')
def pg_idioma(cod: str, volta: str = '/'):
    """Grava o idioma e volta para a página de origem (aceita só caminhos internos)."""
    definir_idioma(cod)
    destino = volta if volta.startswith('/') and not volta.startswith('//') and not urlparse(volta).netloc else '/'
    if destino.startswith('/idioma/'):
        destino = '/'
    return RedirectResponse(destino, status_code=303)


def _bandeira(cod):
    ui.html(IDIOMAS[cod][2], sanitize=False).classes('flex items-center').style(
        'line-height:0;border-radius:2px;box-shadow:0 0 0 1px rgba(0,0,0,.08)')


def seletor_idioma():
    """Botão com a bandeira do idioma atual; o menu lista Português e English."""
    atual = idioma_atual()

    def escolher(cod):
        ui.run_javascript(f"window.location.href = '/idioma/{cod}?volta=' + "
                          "encodeURIComponent(window.location.pathname + window.location.search)")

    with ui.button().props('flat no-caps dense').classes('px-2').tooltip('Idioma / Language'):
        with ui.row().classes('items-center gap-2 no-wrap'):
            _bandeira(atual)
            ui.label(IDIOMAS[atual][1]).classes('text-[13px] font-semibold text-[#1f1d3a]')
            ui.icon('expand_more', size='18px').classes('text-[#6b6a85]')
        with ui.menu().props('anchor="bottom right" self="top right"'):
            for cod, (nome, _sigla, _svg) in IDIOMAS.items():
                with ui.menu_item(on_click=lambda c=cod: escolher(c)).classes('min-w-[170px]'):
                    with ui.row().classes('items-center gap-3 no-wrap w-full'):
                        _bandeira(cod)
                        ui.label(nome).classes('text-[14px]' + (' font-semibold' if cod == atual else ''))
                        ui.space()
                        if cod == atual:
                            ui.icon('check', size='18px').classes('text-indigo-7')
