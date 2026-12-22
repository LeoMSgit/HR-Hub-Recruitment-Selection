"""Visão geral / Gestão de vagas.

Parte da Central de RH (v0.23 modular). Extraído do central_rh_v22.py sem mudar o comportamento.
Os nomes dos outros módulos (funções, constantes, dados em memória) são compartilhados pelo
carregador do main.py — por isso aparecem aqui sem import. Veja main.py.
"""
# flake8: noqa: F821
import asyncio
import csv
import io
import os
import re
import secrets
import sys
import time
from pathlib import Path
from datetime import date, datetime, timedelta
from fastapi.responses import FileResponse, RedirectResponse, Response
from nicegui import app, background_tasks, run, ui
import db
# =====================================================================
# PÁGINA 1 — Visão geral / Gestão de vagas
# =====================================================================
@ui.page('/')
def pg_geral(vaga_sel: int | None = None, etapa: int | None = None, status: str | None = None):
    if (r := guarda(None)) is not None:
        return r
    holder = layout('geral')
    if etapa is not None and not 1 <= etapa <= N_ETAPAS:
        etapa = None
    status = status if status in FILTROS_VAGA else ('Concluídas' if etapa == E_CONCLUIDA else 'Em andamento')
    st = dict(area='Todas', resp='Todos', status=status, etapa=etapa, pagina=1, busca='',
              sel=vaga_sel if vaga_visivel(vaga_sel or -1) else (max(VG(), key=lambda v: (v['solicitacao'], v['id']))['id'] if VG() else None))
    def atualizar(vid=None):
        if vid:
            st['sel'] = vid
        corpo.refresh()
    def set_(**kw):
        st.update(kw)
        corpo.refresh()
    @ui.refreshable
    def corpo():
        termo = st['busca'].lower()
        lista = [v for v in VG()
                 if (st['area'] == 'Todas' or v['area'] == st['area'])
                 and (st['resp'] == 'Todos' or v['responsavel'] == st['resp'])
                 and filtro_vaga(v, st['status'])
                 and (st['etapa'] is None or v['etapa'] == st['etapa'])
                 and (not termo or termo in f"{v['titulo']} {v['area']} {codigo(v)}".lower())]
        lista.sort(key=lambda v: (v['solicitacao'], v['id']), reverse=True)
        porpag = 6
        paginas = max(1, -(-len(lista) // porpag))
        st['pagina'] = min(st['pagina'], paginas)
        pag = lista[(st['pagina'] - 1) * porpag: st['pagina'] * porpag]
        sel = vaga_visivel(st['sel'])
        conta = lambda f: sum(1 for v in VG() if f(v))
        h = hoje()
        mes = lambda v: v['conclusao'] and v['conclusao'].month == h.month and v['conclusao'].year == h.year
        with ui.element('div').classes('w-full grid gap-4 grid-cols-1 xl:grid-cols-[minmax(0,1fr)_330px]'):
            with ui.column().classes('min-w-0 gap-4'):
                titulo_secao(t('Visão geral'),
                             t('Do registro da requisição aprovada à contratação: acompanhe todas as vagas em um só lugar.'),
                             ('Registrar solicitação', lambda: dlg_vaga(holder, atualizar)) if pode('vaga.criar') else None)
                with grade(None, 160):
                    # mesma ordem e mesmas cores do menu lateral
                    kpi('assignment', COR_SOLIC, '#fff', t('Novas solicitações'),
                        conta(lambda v: v['etapa'] <= E_VALIDACAO and em_andamento(v)), t('Ver solicitações'), '/solicitacoes')
                    kpi('work_outline', COR_RECR, '#fff', t('Em recrutamento'),
                        conta(lambda v: v['etapa'] in (E_ABERTURA, E_SELECAO) and em_andamento(v)), t('Ver vagas em andamento'), '/ats')
                    kpi('fact_check', COR_APROV, '#fff', t('Aprovações da contratação'),
                        conta(lambda v: v['etapa'] == E_PROPOSTA and em_andamento(v)), t('Ver aprovações'), '/aprovacoes')
                    kpi('check_circle', COR_CONC, '#fff', t('Concluídas no mês'), conta(mes),
                        t('Ver concluídas'), lambda: set_(etapa=None, status='Concluídas', pagina=1), ativo=st['status'] == 'Concluídas')
                    kpi('pause_circle', '#9a6700', '#fff', t('Em espera'), conta(lambda v: filtro_vaga(v, 'Em espera')),
                        t('Ver em espera'), lambda: set_(etapa=None, status='Em espera', pagina=1), ativo=st['status'] == 'Em espera')
                with ui.element('div').classes('card p-4 w-full'):
                    with ui.row().classes('w-full items-center'):
                        ui.label(t('Etapas do processo')).classes('font-bold')
                        ui.space()
                        ui.label(t('Clique em uma etapa para filtrar a tabela (vagas canceladas não entram na contagem)')).classes('muted text-xs')
                    with ui.element('div').classes('w-full mt-3 grid gap-1').style(f'grid-template-columns:repeat({N_ETAPAS},minmax(70px,1fr))'):
                        for i, nome in enumerate(ETAPAS, 1):
                            bg, fg = NUM_COR[i - 1]
                            q = conta(lambda v, i=i: v['etapa'] == i and not cancelada(v))
                            with ui.column().classes('etapa-btn items-center gap-1').style(
                                    'background:#eef0ff;outline:2px solid #c7c9f7' if st['etapa'] == i else '').on(
                                    'click', lambda i=i: set_(etapa=None if st['etapa'] == i else i, pagina=1,
                                                              status='Concluídas' if i == E_CONCLUIDA else 'Em andamento')):
                                ui.label(str(i)).classes('num').style(f'background:{bg};color:{fg}')
                                ui.label(t(nome)).classes('text-[13px] text-center leading-tight')
                                ui.label(t('{q} vaga{v}', q=q, v="s" if q != 1 else "")).classes('muted text-[11px]')
                with ui.element('div').classes('card p-4 w-full'):
                    with ui.row().classes('w-full items-center gap-2'):
                        ui.label(t('Todas as vagas')).classes('text-xl font-bold')
                        ui.space()
                        ui.select({'Todas': t('Todas'), **{x: x for x in AREAS}}, value=st['area'], label=t('Departamento'),
                                  on_change=lambda e: set_(area=e.value, pagina=1)).props('outlined dense').classes('w-36')
                        ui.select({'Todos': t('Todos'), **{x: x for x in RESPONSAVEIS}}, value=st['resp'], label=t('Responsável'),
                                  on_change=lambda e: set_(resp=e.value, pagina=1)).props('outlined dense').classes('w-36')
                        ui.select({f: t(f) for f in FILTROS_VAGA}, value=st['status'], label=t('Situação'),
                                  on_change=lambda e: set_(status=e.value, pagina=1)).props('outlined dense').classes('w-36')
                    if st['etapa'] or st['busca']:
                        with ui.row().classes('items-center gap-2 mt-2'):
                            if st['etapa']:
                                ui.chip(t('Etapa: {v}', v=t(ETAPAS[st['etapa'] - 1])), removable=True, color='indigo-1',
                                        on_value_change=lambda: set_(etapa=None)).props('dense')
                            if st['busca']:
                                ui.chip(t('Busca: {busca}', busca=st['busca']), removable=True, color='indigo-1',
                                        on_value_change=lambda: (busca.set_value(''), set_(busca=''))).props('dense')
                    g = tabela([t('Vaga / Departamento'), t('Registro ↓'), t('Etapa atual'), t('Responsável RH'), t('Candidatos'), t('Próxima ação'), ''],
                               '2.3fr 1fr 1.7fr 1.1fr .8fr 1.3fr 44px')
                    with g:
                        for v in pag:
                            n = len(ativos_da_vaga(v['id']))
                            clique = lambda v=v: set_(sel=v['id'])
                            with ui.element('div').classes('contents row-hover' + (' rowsel' if v['id'] == st['sel'] else '')):
                                with ui.element('div').classes('td gap-2 cursor-pointer').on('click', clique):
                                    ui.icon(ICONES.get(v['area'], 'work_outline')).classes('text-[#45435e]')
                                    ui.label(f"{v['titulo']} • {v['area']}").classes('line-through muted' if cancelada(v) else '')
                                ui.label(fmt(v['solicitacao'])).classes('td cursor-pointer').on('click', clique)
                                with ui.element('div').classes('td cursor-pointer gap-1 flex-wrap').on('click', clique):
                                    pill(v['etapa'])
                                    sit_pill(v)
                                ui.label((v['responsavel'] or t('A definir'))).classes('td cursor-pointer').on('click', clique)
                                ui.label(str(n) if v['etapa'] >= E_ABERTURA else '—').classes('td justify-center cursor-pointer').on('click', clique)
                                if concluida(v) or cancelada(v):
                                    ui.label(t(acao(v))).classes('td muted')
                                else:
                                    ui.label(t(acao(v)) + ' →').classes('td link').on(
                                        'click', lambda v=v: (set_(sel=v['id']), executar_acao(holder, v, atualizar, atualizar)))
                                with ui.element('div').classes('td'):
                                    with ui.button(icon='more_horiz').props('flat dense round'):
                                        with ui.menu():
                                            ui.menu_item(t('Ver detalhes'), lambda v=v: set_(sel=v['id']))
                                            ui.menu_item(t('Abrir página da vaga'), lambda v=v: ui.navigate.to(f"/vaga/{v['id']}"))
                                            ui.menu_item(t('Editar solicitação'), lambda v=v: dlg_vaga(holder, atualizar, v))
                                            if ativa(v) and not concluida(v):
                                                ui.menu_item(t('Avançar etapa'), lambda v=v: tentar_avancar(holder, v, atualizar))
                                            if v['etapa'] == E_PROPOSTA and ativa(v):
                                                ui.menu_item(t('Aprovações da contratação'), lambda: ui.navigate.to('/aprovacoes'))
                                            if v['etapa'] > E_RECEBIDA and not cancelada(v):
                                                ui.menu_item(t('Voltar etapa'), lambda v=v: voltar_etapa(holder, v, atualizar))
                                            if v['etapa'] in RECRUTAMENTO and not cancelada(v):
                                                ui.menu_item(t('Abrir painel de recrutamento'),
                                                             lambda v=v: ui.navigate.to(f"/ats?vaga_id={v['id']}"))
                                            ui.separator()
                                            itens_situacao(holder, v, atualizar)
                                            ui.menu_item(t('Ver histórico'), lambda v=v: dlg_historico(holder, v))
                    if not pag:
                        vazio(t('Nenhuma vaga para os filtros selecionados.'))
                    with ui.row().classes('w-full items-center mt-2'):
                        ui.label(t('Exibindo {n_pag} de {n_lista} vagas.', n_pag=len(pag), n_lista=len(lista))).classes('muted text-[13px]')
                        ui.space()
                        ui.button(icon='chevron_left', on_click=lambda: set_(pagina=st['pagina'] - 1)).props(
                            'flat dense' + (' disable' if st['pagina'] == 1 else ''))
                        for p in range(1, paginas + 1):
                            ui.button(str(p), on_click=lambda p=p: set_(pagina=p)).props(
                                'dense ' + ('unelevated color=indigo-1 text-color=indigo-9' if p == st['pagina'] else 'flat'))
                        ui.button(icon='chevron_right', on_click=lambda: set_(pagina=st['pagina'] + 1)).props(
                            'flat dense' + (' disable' if st['pagina'] == paginas else ''))
                with ui.element('div').classes('card p-4 w-full'):
                    ui.label(t('Ações prioritárias')).classes('font-bold')
                    with grade(None, 220).classes('mt-2'):
                        for ic, cor, n, txt, dest in [
                                ('person_search', COR_RECR, sum(c['col'] == 0 for c in CS_ativos()), 'candidatos aguardando triagem', '/candidatos?col=0'),
                                ('event', COR_RECR, len(entrevistas_semana()), 'entrevistas nesta semana', '/entrevistas?filtro=semana'),
                                ('link_off', COR_APROV, sum(1 for e in entrevistas_futuras() if not e['teams']), 'entrevistas sem link do Teams', '/entrevistas?filtro=semlink')]:
                            with ui.row().classes('card kpi p-3 items-center no-wrap').on('click', lambda d=dest: ui.navigate.to(d)):
                                with ui.element('div').classes('icbox').style(f'background:{cor}1f;width:40px;height:40px'):
                                    ui.icon(ic).style(f'color:{cor}')
                                ui.label(str(n)).classes('text-[26px] font-bold')
                                ui.label(t(txt)).classes('muted text-[13px] flex-1')
                                ui.icon('chevron_right').classes('muted')
            # ---------- painel de detalhes
            with ui.element('div').classes('card p-5 self-start w-full'):
                with ui.row().classes('w-full items-center'):
                    ui.label(t('Detalhes da solicitação')).classes('text-xl font-bold')
                    ui.space()
                    if sel:
                        with ui.button(icon='more_horiz').props('flat dense round'):
                            with ui.menu():
                                ui.menu_item(t('Abrir página da vaga'), lambda: ui.navigate.to(f"/vaga/{sel['id']}"))
                                ui.menu_item(t('Editar solicitação'), lambda: dlg_vaga(holder, atualizar, sel))
                                if not cancelada(sel):
                                    ui.menu_item(t('Voltar etapa'), lambda: voltar_etapa(holder, sel, atualizar))
                                itens_situacao(holder, sel, atualizar)
                                ui.menu_item(t('Ver histórico'), lambda: dlg_historico(holder, sel))
                if not sel:
                    vazio(t('Selecione uma vaga na tabela.'))
                    return
                with ui.row().classes('w-full items-center mt-3 gap-1'):
                    ui.label(codigo(sel)).classes('muted')
                    ui.space()
                    pill(sel['etapa'])
                    sit_pill(sel)
                ui.label(sel['titulo']).classes('text-[24px] font-bold leading-tight')
                if not ativa(sel) and not concluida(sel):
                    bg, fg, ic = COR_SIT[sit(sel)]
                    with ui.row().classes('w-full items-center no-wrap gap-2 p-2 rounded mt-2').style(f'background:{bg};color:{fg}'):
                        ui.icon(ic)
                        ui.label(t(SITUACOES[sit(sel)]) + (f": {sel['motivo_situacao']}" if sel.get('motivo_situacao') else '')
                                 ).classes('text-[13px] flex-1')
                        if pode('vaga.etapa', sel):
                            ui.button(t('Reativar'), on_click=lambda: dlg_situacao(holder, sel, SIT_ATIVA, atualizar)).props(
                                'flat dense no-caps').style(f'color:{fg}')
                ui.linear_progress(value=sel['etapa'] / N_ETAPAS, show_value=False, color='indigo-6').classes('mt-2 rounded')
                ui.label(t('Etapa {etapa} de {N_ETAPAS}', etapa=sel['etapa'], N_ETAPAS=N_ETAPAS)).classes('muted text-xs')
                with ui.element('div').classes('grid gap-y-2 gap-x-2 mt-3 text-sm').style('grid-template-columns:150px 1fr'):
                    for k, val in [('Departamento:', sel['area']), ('Solicitante:', sel['solicitante']),
                                   ('Registrada em:', fmt(sel['solicitacao'])), ('Motivo:', t(sel['motivo'] or '')),
                                   ('Posições:', t('{n} de {total} preenchida(s)', n=preenchidas(sel), total=sel['posicoes'])),
                                   ('Responsável RH:', sel['responsavel'] or t('A definir')),
                                   ('Local:', sel['local']), ('Início do recrutamento:', fmt(sel['inicio'])),
                                   ('Contrato:', t(TIPOS_CONTRATO.get(sel.get('tipo_contrato'), 'A definir'))),
                                   ('Prioridade:', t(PRIORIDADES.get(sel.get('prioridade') or 'normal', 'Normal'))),
                                   ('Prazo desejado:', fmt(sel.get('prazo'))), ('Faixa salarial:', faixa(sel))]:
                        ui.label(t(k)).classes('muted')
                        ui.label(str(val))
                if sel['descricao']:
                    ui.label(sel['descricao']).classes('text-[13px] mt-2 p-2 rounded').style('background:#f7f7fb')
                ui.button(t('Observações da equipe ({n_obs_da_vaga})', n_obs_da_vaga=len(obs_da_vaga(sel))), icon='forum',
                          on_click=lambda: dlg_obs_vaga(holder, sel, atualizar)).props('flat dense no-caps color=indigo-7').classes('mt-2')
                ui.separator().classes('my-4')
                ui.label(t('Preparação da abertura')).classes('font-bold')
                def marcar(i, valor):
                    if negar('vaga.checklist', sel):
                        atualizar()
                        return
                    if sel['etapa'] >= E_SELECAO or sel['checklist'][i] == valor or cancelada(sel):
                        atualizar()  # tela desatualizada: outra pessoa já mudou a vaga
                        return
                    sel['checklist'][i] = valor
                    if gravar('vaga', sel):
                        log(f"{sel['titulo']}: “{CHECK[i]}” {'concluído' if valor else 'reaberto'}", sel['id'])
                    else:
                        atualizar()
                for i, item in enumerate(CHECK):
                    ui.checkbox(t(item), value=sel['checklist'][i], on_change=lambda e, i=i: marcar(i, e.value)).props(
                        'color=indigo-7' + (' disable' if sel['etapa'] >= E_SELECAO or cancelada(sel) or not pode('vaga.checklist', sel) else ''))
                if sel['etapa'] <= E_VALIDACAO:
                    ui.label(t('Os 3 primeiros itens são obrigatórios para iniciar o alinhamento e a abertura.')).classes('muted text-xs')
                parada = concluida(sel) or not ativa(sel)
                ui.button(t(rotulo_botao(sel)), icon='arrow_forward',
                          on_click=lambda: executar_acao(holder, sel, atualizar, atualizar)
                          ).props('no-caps unelevated color=indigo-7' + (' disable' if parada else '')).classes('w-full mt-3')
                if sel['etapa'] in (E_SELECAO, E_PROPOSTA) and ativa(sel):
                    ui.button(t('Avançar etapa da vaga'), icon='skip_next',
                              on_click=lambda: tentar_avancar(holder, sel, atualizar)).props(
                        'no-caps outline color=indigo-7').classes('w-full mt-2')
                if sel['etapa'] == E_ABERTURA and not cancelada(sel):
                    ui.button(t('Abrir painel da vaga'), icon='view_kanban',
                              on_click=lambda: ui.navigate.to(f"/ats?vaga_id={sel['id']}")).props(
                        'no-caps outline color=indigo-7').classes('w-full mt-2')
                ui.button(t('Abrir página da vaga'), icon='open_in_new', on_click=lambda: ui.navigate.to(f"/vaga/{sel['id']}")).props('no-caps outline color=indigo-7').classes('w-full mt-2')
                ui.button(t('Ver histórico'), on_click=lambda: dlg_historico(holder, sel)).props(
                    'no-caps outline color=indigo-7').classes('w-full mt-2')
    with ui.column().classes('w-full gap-3'):
        with ui.row().classes('w-full'):
            busca = ui.input(placeholder=t('Buscar vaga, departamento ou código REQ...'),
                             on_change=lambda e: set_(busca=(e.value or '').strip(), pagina=1)).props(
                'outlined dense clearable debounce=300').classes('w-full max-w-md bg-white')
            with busca.add_slot('prepend'):
                ui.icon('search')
        corpo()
 