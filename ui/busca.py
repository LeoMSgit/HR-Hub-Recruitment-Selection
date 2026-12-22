"""Busca única no cabeçalho (v0.25): vagas, código REQ e candidatos.

Parte da Central de RH (v0.25 modular). Os nomes dos outros módulos (funções, constantes, dados em
memória) são compartilhados pelo carregador do main.py — por isso aparecem aqui sem import.
Respeita as permissões: só aparecem vagas visíveis (VG) e candidatos visíveis (PS); o e-mail só entra
na busca para quem pode ver os dados do candidato. O texto digitado não é gravado em lugar nenhum.
"""
# flake8: noqa: F821
import re
import unicodedata

from nicegui import ui

BUSCA_MIN = 2      # mínimo de caracteres para pesquisar
BUSCA_MAX = 60     # tamanho máximo do texto pesquisado
BUSCA_LIMITE = 6   # resultados por grupo


def busca_norm(texto):
    """Minúsculas e sem acentos: 'José' casa com 'jose'."""
    s = unicodedata.normalize('NFKD', str(texto or '').lower())
    return ''.join(ch for ch in s if not unicodedata.combining(ch))


def _busca_score(campos, tokens, principal):
    """0 = começa com o texto, 1 = alguma palavra começa, 2 = contém, None = não casa. Todas as palavras precisam casar."""
    alvo = busca_norm(' '.join(str(c or '') for c in campos))
    if not all(t in alvo for t in tokens):
        return None
    p = busca_norm(principal)
    if p.startswith(' '.join(tokens)):
        return 0
    if any(w.startswith(tokens[0]) for w in re.split(r'\W+', p)):
        return 1
    return 2


def busca_global_resultados(texto, limite=BUSCA_LIMITE):
    """Retorna (vagas, candidatos): listas de dicts com titulo, sub, icone, rota."""
    texto = (texto or '').strip()[:BUSCA_MAX]
    n = busca_norm(texto)
    if len(n) < BUSCA_MIN:
        return [], []
    tokens = n.split()
    compacto = re.sub(r'[^a-z0-9]', '', n)
    so_numero = compacto.isdigit() and compacto == re.sub(r'[\s\-_/.]', '', n)  # '45', '2026-045' (sem letras)
    vagas = []
    for v in VG():
        cod = busca_norm(codigo(v))
        cod_compacto = re.sub(r'[^a-z0-9]', '', cod)
        if so_numero:  # só número: id da vaga ou final do código (evita listar o ano inteiro)
            sc = 0 if (str(v['id']) == compacto.lstrip('0') or cod_compacto.endswith(compacto.zfill(3))) else None
        elif compacto and (cod_compacto == compacto or cod_compacto.startswith(compacto)) and 'req' in n:
            sc = 0
        else:
            sc = _busca_score([v['titulo'], v['area'], v.get('solicitante'), v.get('responsavel'), codigo(v)],
                              tokens, v['titulo'])
        if sc is None:
            continue
        sub = f"{codigo(v)} • {v['area']} • {t(ETAPAS[v['etapa'] - 1])}"
        if not ativa(v) and not concluida(v):
            sub += f" • {t(SITUACOES[sit(v)])}"
        vagas.append((sc, -v['id'], dict(titulo=v['titulo'], sub=sub, icone=ICONES.get(v['area'], 'work_outline'),
                                          rota=f"/vaga/{v['id']}", cancelada=cancelada(v))))
    cands = []
    if not so_numero:
        for p in PS():
            campos = [p['nome'], ' '.join(p.get('tags') or [])]
            if '@' in n and dados_pessoa_ok(p):   # e-mail só entra se o texto tiver @ (evita casar todo '.com') e só para quem pode vê-lo
                campos.append(p.get('email') or '')
            sc = _busca_score(campos, tokens, p['nome'])
            if sc is None:
                continue
            ult = ultima_candidatura(p)
            vo = vaga_visivel(ult['vaga_id']) if ult else None
            sub = (f"{vo['titulo']} • {t(COLUNAS[ult['col']][0])}" if vo else t('Banco de talentos'))
            cands.append((sc, p['nome'].lower(), dict(titulo=p['nome'], sub=sub, icone='person',
                                                      rota=f"/candidato/{p['id']}", cancelada=False)))
    vagas.sort(key=lambda x: x[:2])
    cands.sort(key=lambda x: x[:2])
    return [x[2] for x in vagas[:limite]], [x[2] for x in cands[:limite]]


def busca_global():
    """Caixa de busca do cabeçalho com painel de resultados logo abaixo."""
    est = dict(q='')
    with ui.element('div').classes('relative max-md:hidden').style('width:min(420px,34vw)'):
        entrada = ui.input(placeholder=t('Buscar vaga, REQ ou candidato...')).props(
            'outlined dense clearable debounce=250 maxlength=60 autocomplete=off').classes('w-full').style('background:#fff')
        with entrada.add_slot('prepend'):
            ui.icon('search')
        painel = ui.element('div').classes('card').style(
            'position:absolute;top:44px;left:0;right:0;z-index:3000;max-height:70vh;overflow-y:auto;box-shadow:0 8px 24px rgba(15,23,42,.18)')
        painel.set_visibility(False)

        def fechar():
            painel.set_visibility(False)

        def abrir(rota):
            fechar()
            ui.navigate.to(rota)

        @ui.refreshable
        def resultados():
            vagas, cands = busca_global_resultados(est['q'])
            if not vagas and not cands:
                ui.label(t('Nenhum resultado. Tente o código (REQ-2026-045), o título da vaga ou o nome do candidato.')).classes(
                    'muted text-[12px] p-3')
                return
            for titulo, itens in (('Vagas', vagas), ('Candidatos', cands)):
                if not itens:
                    continue
                ui.label(titulo.upper()).classes('nav-sec').style('padding:10px 12px 2px')
                for it in itens:
                    # mousedown (e não click): dispara antes de o campo perder o foco e fechar o painel
                    with ui.row().classes('w-full items-center no-wrap gap-2 px-3 py-2 cursor-pointer hover:bg-[#f4f6fb]').on(
                            'mousedown', lambda r=it['rota']: abrir(r)):
                        ui.icon(it['icone'], color='indigo-6').classes('text-lg')
                        with ui.column().classes('gap-0 min-w-0'):
                            ui.label(it['titulo']).classes('text-[13px] font-semibold' + (' line-through muted' if it['cancelada'] else ''))
                            ui.label(it['sub']).classes('muted text-[11px]')
            ui.element('div').classes('pb-1')

        with painel:
            resultados()

        def ao_digitar(e):
            est['q'] = (e.value or '').strip()
            if len(busca_norm(est['q'])) < BUSCA_MIN:
                fechar()
                return
            resultados.refresh()
            painel.set_visibility(True)

        def abrir_primeiro():
            vagas, cands = busca_global_resultados(est['q'])
            primeiro = (vagas or cands or [None])[0]
            if primeiro:
                abrir(primeiro['rota'])

        entrada.on_value_change(ao_digitar)
        entrada.on('keydown.enter', abrir_primeiro)
        entrada.on('keydown.escape', fechar)
        entrada.on('blur', lambda: ui.timer(0.2, fechar, once=True))
        entrada.on('focus', lambda: est['q'] and len(busca_norm(est['q'])) >= BUSCA_MIN and painel.set_visibility(True))
    return entrada
 