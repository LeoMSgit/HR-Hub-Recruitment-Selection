"""Tabelas ordenáveis, paginação e validação junto ao campo (v0.26).

Parte da Central de RH (v0.26 modular). Os nomes dos outros módulos (funções, constantes, dados em
memória) são compartilhados pelo carregador do main.py — por isso aparecem aqui sem import.
"""
# flake8: noqa: F821
import unicodedata
from datetime import date

from nicegui import ui

TAM_PAGINA_PADRAO = 25
OPCOES_PAGINA = [10, 25, 50, 100]


# ---------------------------------------------------------------------
# Ordenação
# ---------------------------------------------------------------------
def chave_texto(s):
    """Chave de ordenação sem acento e sem diferença de maiúsculas: 'Álvaro' fica junto de 'Alvaro'."""
    t = unicodedata.normalize('NFKD', str(s or '').lower())
    return ''.join(ch for ch in t if not unicodedata.combining(ch))


def estado_tabela(coluna, desc=False, tam=TAM_PAGINA_PADRAO):
    """Estado de uma tabela: coluna de ordenação, sentido, página e tamanho da página."""
    return dict(col=coluna, desc=desc, pag=1, tam=tam)


def ordenar(itens, estado, chaves):
    """Ordena `itens` conforme o estado. `chaves`: {nome_da_coluna: função que devolve a chave}.
    Coluna desconhecida mantém a ordem recebida. Empate: mantém a ordem original (ordenação estável)."""
    fn = chaves.get(estado.get('col'))
    return sorted(itens, key=fn, reverse=bool(estado.get('desc'))) if fn else list(itens)


def tabela_ord(colunas, larguras, estado, ao_mudar):
    """Como tabela(), mas os títulos com chave ordenam ao clicar. `colunas`: [(rótulo, chave_ou_None), ...]."""
    def alternar(chave):
        if estado['col'] == chave:
            estado['desc'] = not estado['desc']
        else:
            estado['col'], estado['desc'] = chave, False
        estado['pag'] = 1
        ao_mudar()
    caixa = ui.element('div').classes('w-full overflow-x-auto')
    with caixa:
        g = ui.element('div').classes('min-w-[760px]').style(f'display:grid;grid-template-columns:{larguras}')
        with g:
            for rotulo, chave in colunas:
                if not chave:
                    ui.label(rotulo).classes('th')
                    continue
                ativa_ = estado['col'] == chave
                seta = (' ▼' if estado['desc'] else ' ▲') if ativa_ else ''
                lbl = ui.label(rotulo + seta).classes('th cursor-pointer select-none').style(
                    'color:#1e3a8a' if ativa_ else '').on('click', lambda c=chave: alternar(c))
                lbl.props(f"role=columnheader aria-sort={('descending' if estado['desc'] else 'ascending') if ativa_ else 'none'}")
                lbl.tooltip(t('Clique para ordenar'))
    return g


# ---------------------------------------------------------------------
# Paginação
# ---------------------------------------------------------------------
def paginar(itens, estado):
    """Devolve (itens_da_página, total, nº_de_páginas) e corrige a página atual se ela deixou de existir."""
    total = len(itens)
    tam = max(1, int(estado.get('tam') or TAM_PAGINA_PADRAO))
    paginas = max(1, -(-total // tam))
    estado['pag'] = min(max(1, int(estado.get('pag') or 1)), paginas)
    ini = (estado['pag'] - 1) * tam
    return itens[ini:ini + tam], total, paginas


def rodape_paginacao(estado, total, paginas, ao_mudar, unidade='registro(s)'):
    """Linha com 'Mostrando a–b de N', seletor de tamanho e botões de página."""
    tam = max(1, int(estado.get('tam') or TAM_PAGINA_PADRAO))
    a = 0 if not total else (estado['pag'] - 1) * tam + 1
    b = min(total, estado['pag'] * tam)
    def mudar_pagina(e):
        if e.value and e.value != estado['pag']:
            estado['pag'] = e.value
            ao_mudar()
    def mudar_tam(e):
        estado['tam'], estado['pag'] = int(e.value), 1
        ao_mudar()
    with ui.row().classes('w-full items-center gap-3 mt-2'):
        ui.label((t('Mostrando {a}–{b} de {total} {unidade}', a=a, b=b, total=total, unidade=t(unidade)) if total else f'0 {t(unidade)}')).classes('muted text-[13px]')
        ui.space()
        if total > min(OPCOES_PAGINA):
            ui.select(OPCOES_PAGINA, value=tam if tam in OPCOES_PAGINA else TAM_PAGINA_PADRAO, label=t('Por página'),
                      on_change=mudar_tam).props('outlined dense').classes('w-28')
        if paginas > 1:
            ui.pagination(1, paginas, direction_links=True, value=estado['pag'], on_change=mudar_pagina).props(
                'color=indigo-7 max-pages=7 boundary-links')


# ---------------------------------------------------------------------
# Validação junto ao campo
# ---------------------------------------------------------------------
def v_obrigatorio(msg='Campo obrigatório', min_chars=1):
    """Validação para ui.input/ui.select/ui.number: texto com ao menos `min_chars` caracteres (ou valor escolhido)."""
    def f(valor):  # v0.32: mensagem traduzida na hora de exibir
        if valor is None:
            return t(msg)
        if isinstance(valor, (int, float)):
            return None
        if isinstance(valor, (list, tuple, set)):
            return None if valor else t(msg)
        return None if len(str(valor).strip()) >= min_chars else t(msg)
    return f


def v_email(msg='E-mail inválido', obrigatorio=False):
    def f(valor):
        txt = (valor or '').strip()  # (não usar o nome t: é a função de tradução)
        if not txt:
            return t('Informe o e-mail') if obrigatorio else None
        return None if EMAIL_OK.match(txt) else t(msg)
    return f


def validar_campos(*campos):
    """Valida todos os campos de uma vez (cada um mostra a própria mensagem). True se todos estiverem ok."""
    resultados = [c.validate() for c in campos if c is not None]
    return all(resultados)


def aviso_campos():
    ui.notify(t('Corrija os campos destacados em vermelho.'), type='warning')
 