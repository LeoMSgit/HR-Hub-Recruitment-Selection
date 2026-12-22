"""Vagas em andamento / Painel de recrutamento.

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
# PÁGINA 2 — Vagas em andamento / Painel de recrutamento (ATS)
# =====================================================================
@ui.page('/ats')
def pg_ats(vaga_id: int | None = None):
    if (r := guarda(None)) is not None:
        return r
    holder = layout('andamento')
    registrar_acesso('consulta', 'Painel da vaga' + (f' {codigo(vaga(vaga_id))}' if vaga_id and vaga(vaga_id) else ''))
    st = dict(depto='Todos', resp='Todos', vaga=vaga_id, arrastando=None, ver_encerrados=False)
    def abertas():
        return [v for v in sorted(VG(), key=lambda v: (not ativa(v), v['etapa'], -v['id']))
                if v['etapa'] in RECRUTAMENTO and not cancelada(v)
                and (st['depto'] == 'Todos' or v['area'] == st['depto'])
                and (st['resp'] == 'Todos' or v['responsavel'] == st['resp'])]
    def atualizar(vid=None):
        if vid:
            st['vaga'] = vid
        corpo.refresh()
        lateral.refresh()
    def mover(c, col):
        v = vaga(c['vaga_id'])
        if v and not ativa(v):
            ui.notify(t('Vaga em espera: reative a vaga para mover candidatos.'), type='warning')
            atualizar()
            return
        mover_ui(c, col, atualizar, holder)
    def soltar(col):
        c = cand(st['arrastando'] or -1)
        st['arrastando'] = None
        if c:
            mover(c, col)
    @ui.refreshable
    def corpo():
        lista = abertas()
        ids = [v['id'] for v in lista]
        if st['vaga'] not in ids:
            if st['vaga'] and st['vaga'] == vaga_id and vaga(st['vaga']):
                ui.notify(t('{titulo} não está em recrutamento (etapas {E_ABERTURA} a {E_PROPOSTA}, não cancelada).', titulo=vaga(st['vaga'])['titulo'], E_ABERTURA=E_ABERTURA, E_PROPOSTA=E_PROPOSTA), type='warning')
            st['vaga'] = ids[0] if ids else None
        atual = vaga(st['vaga']) if st['vaga'] else None
        ativos = sum(1 for c in CS_ativos() if c['vaga_id'] in ids and c['col'] < COL_CONTRATADO)
        ent_sem = sum(1 for e in entrevistas_semana() if cand(e['cand_id']) and cand(e['cand_id'])['vaga_id'] in ids)
        with ui.row().classes('w-full items-end gap-3'):
            with ui.column().classes('gap-0'):
                ui.label(t('Vagas em andamento')).classes('text-[28px] font-bold')
                ui.label(t('Painel de recrutamento: candidatos ativos de cada vaga aberta, por etapa da candidatura.')).classes('muted')
            ui.space()
            ui.select({'Todos': t('Todos'), **{x: x for x in AREAS}}, value=st['depto'], label=t('Departamento'),
                      on_change=lambda e: (st.update(depto=e.value), atualizar())).props('outlined dense').classes('w-40 bg-white')
            ui.select({'Todos': t('Todos'), **{x: x for x in RESPONSAVEIS}}, value=st['resp'], label=t('Responsável'),
                      on_change=lambda e: (st.update(resp=e.value), atualizar())).props('outlined dense').classes('w-40 bg-white')
            if pode('cand.gerenciar'):
                ui.button(t('Selecionar candidatos'), icon='person_search',
                          on_click=lambda: dlg_selecionar_cand(holder, atualizar, st['vaga'])).props('no-caps unelevated color=indigo-7')
        with grade(None, 200):
            kpi('work_outline', COR_RECR, '#fff', t('Vagas em recrutamento'), len(lista), t('Ver na visão geral'), '/')
            kpi('groups', COR_RECR, '#fff', t('Candidatos ativos'), ativos, t('Ver candidatos'), '/candidatos')
            kpi('event', COR_RECR, '#fff', t('Entrevistas na semana'), ent_sem, t('Ver agenda'), '/entrevistas?filtro=semana')
            kpi('schedule', COR_CONC, '#fff', t('Tempo médio de contratação'), tempo_medio(), t('Ver relatório'), '/relatorios')
        with ui.element('div').classes('card p-4 w-full'):
            if not atual:
                vazio(t('Nenhuma vaga em recrutamento para os filtros selecionados.'))
                return
            cs = ativos_da_vaga(atual['id'])
            encerrados = [c for c in cands_da_vaga(atual['id']) if not cand_ativo(c)]
            with ui.row().classes('w-full items-center gap-2'):
                with ui.column().classes('gap-0'):
                    ui.label(atual['titulo']).classes('text-[20px] font-bold')
                    ui.label(t('{codigo}  |  {area}  |  {local}  |  Publicada em {fmt}', codigo=codigo(atual), area=atual['area'], local=atual['local'], fmt=fmt(atual['publicada']))).classes('muted text-[13px]')
                pill(atual['etapa'])
                sit_pill(atual)
                ui.space()
                ui.select({v['id']: f"{v['titulo']} • {v['area']}" + ('' if ativa(v) else t(' (em espera)')) for v in lista},
                          value=atual['id'], label=t('Trocar vaga'), on_change=lambda e: atualizar(e.value)).props('outlined dense').classes('w-64')
                ui.label(t('Ver detalhes da vaga  →')).classes('link').on('click', lambda: ui.navigate.to(f"/?vaga_sel={atual['id']}"))
                with ui.button(icon='more_horiz').props('flat dense round'):
                    with ui.menu():
                        if ativa(atual):
                            ui.menu_item(t('Selecionar candidatos cadastrados'), lambda: dlg_selecionar_cand(holder, atualizar, atual['id']))
                            ui.menu_item(t('Avançar vaga para {v}', v=t(ETAPAS[atual['etapa']])), lambda: tentar_avancar(holder, atual, atualizar))
                        ui.menu_item(t('Voltar etapa da vaga'), lambda: voltar_etapa(holder, atual, atualizar))
                        ui.separator()
                        itens_situacao(holder, atual, atualizar)
                        ui.menu_item(t('Ver histórico'), lambda: dlg_historico(holder, atual))
            if not ativa(atual):
                bg, fg, ic = COR_SIT[sit(atual)]
                with ui.row().classes('w-full items-center no-wrap gap-2 p-2 rounded mt-2').style(f'background:{bg};color:{fg}'):
                    ui.icon(ic)
                    ui.label(t('Vaga em espera') + (f": {atual['motivo_situacao']}" if atual.get('motivo_situacao') else '') + t('. Os candidatos ficam congelados até a reativação.')).classes('text-[13px] flex-1')
                    if pode('vaga.etapa', atual):
                        ui.button(t('Reativar'), on_click=lambda: dlg_situacao(holder, atual, SIT_ATIVA, atualizar)).props('flat dense no-caps').style(f'color:{fg}')
            ui.label(t('Arraste os cartões entre as colunas ou use o menu ··· de cada candidato. '
                     'Reprovados e desistentes saem do quadro e ficam em “Encerrados”.')).classes('muted text-xs mt-1')
            with ui.element('div').classes('w-full overflow-x-auto'):
                with ui.element('div').classes('grid gap-3 mt-3 min-w-[900px]').style('grid-template-columns:repeat(5,minmax(0,1fr))'):
                    for i, (nome, cor) in enumerate(COLUNAS):
                        col_cs = [c for c in cs if c['col'] == i]
                        with ui.column().classes('kcol gap-2') as coluna:
                            coluna.on('dragover.prevent', lambda: None)
                            coluna.on('drop', lambda i=i: soltar(i))
                            with ui.row().classes('w-full items-center rounded-md px-3 py-2').style(f'background:{cor}'):
                                ui.label(nome).classes('font-semibold text-[14px]')
                                ui.space()
                                ui.label(str(len(col_cs))).classes('text-[13px] font-semibold')
                            for c in col_cs:
                                with ui.element('div').classes('card kcard p-3 w-full').props('draggable=true') as kc:
                                    kc.on('dragstart', lambda c=c: st.update(arrastando=c['id']))
                                    with ui.row().classes('items-start no-wrap gap-2 w-full'):
                                        avatar(c['nome'])
                                        with ui.column().classes('gap-0 flex-1 min-w-0'):
                                            ui.label(c['nome']).classes('font-semibold text-[13px] link').on('click', lambda c=c: abrir_ficha(c))
                                            ui.label((t('Inscrito em ') if i == 0 else t('Atualizado em ')) + fmt(c['data'])).classes('muted text-[11px]')
                                        with ui.button(icon='more_horiz').props('flat dense round size=sm'):
                                            menu_candidato(holder, c, atualizar, no_painel=True)
                                    with ui.row().classes('gap-0'):
                                        for tg in c['tags']:
                                            ui.label(tg).classes('tag')
                            if not col_cs:
                                ui.label(t('Solte um candidato aqui')).classes('muted text-xs w-full text-center py-6')
            if encerrados:
                with ui.row().classes('w-full items-center mt-3 cursor-pointer').on(
                        'click', lambda: (st.update(ver_encerrados=not st['ver_encerrados']), corpo.refresh())):
                    ui.icon('expand_less' if st['ver_encerrados'] else 'expand_more', color='grey-7')
                    ui.label(t('Encerrados ({n_encerrados}): reprovados e desistentes', n_encerrados=len(encerrados))).classes('font-semibold text-[14px]')
                if st['ver_encerrados']:
                    with grade(None, 260).classes('mt-2'):
                        for c in encerrados:
                            with ui.row().classes('card p-3 items-center no-wrap gap-2 opacity-80'):
                                avatar(c['nome'])
                                with ui.column().classes('gap-0 flex-1 min-w-0'):
                                    ui.label(c['nome']).classes('font-semibold text-[13px] link').on('click', lambda c=c: abrir_ficha(c))
                                    ui.label(t('Estava em {v} • {fmt}', v=t(COLUNAS[c['col']][0]), fmt=fmt(c['data']))).classes('muted text-[11px]')
                                    if c.get('motivo_saida'):
                                        ui.label(c['motivo_saida']).classes('muted text-[11px]')
                                status_pill_cand(c)
                                with ui.button(icon='more_horiz').props('flat dense round size=sm'):
                                    menu_candidato(holder, c, atualizar, no_painel=True)
    @ui.refreshable
    def lateral():
        with ui.element('div').classes('card p-4 w-full'):
            with ui.row().classes('w-full items-center'):
                ui.label(t('Próximas entrevistas da vaga')).classes('text-[18px] font-bold')
                ui.space()
                ui.label(t('Ver agenda →')).classes('link').on('click', lambda: ui.navigate.to('/entrevistas'))
            prox = [e for e in entrevistas_futuras() if cand(e['cand_id']) and cand(e['cand_id'])['vaga_id'] == st['vaga']][:3]
            if not prox:
                vazio(t('Nenhuma entrevista agendada para esta vaga.'))
            for e in prox:
                c = cand(e['cand_id'])
                with ui.row().classes('card p-3 mt-3 w-full no-wrap items-start'):
                    with ui.column().classes('items-center gap-0 rounded-md px-2 py-1').style('background:#eef0f7'):
                        ui.label(t(DIAS[e['data'].weekday()])).classes('muted text-[11px]')
                        ui.label(str(e['data'].day)).classes('text-[20px] font-bold leading-tight')
                        ui.label(t(MESES[e['data'].month - 1])).classes('muted text-[11px]')
                    with ui.column().classes('gap-0 flex-1 min-w-0'):
                        ui.label(c['nome'] if c else '—').classes('font-semibold text-[13px]')
                        ui.label(f"{e['inicio']} – {e['fim']}").classes('text-[13px]')
                        ui.label(t(e['tipo'])).classes('muted text-[13px]')
                        ui.button(t('Entrar no Teams'), on_click=lambda e=e: entrar_teams(e)).props(
                            'no-caps outline dense color=indigo-7').classes('mt-2')
        atual = vaga(st['vaga']) if st['vaga'] else None
        with ui.element('div').classes('card p-4 w-full mt-4'):
            with ui.row().classes('w-full items-center'):
                ui.label(t('Aprovações da contratação')).classes('text-[18px] font-bold')
                ui.space()
                if atual and atual['etapa'] == E_PROPOSTA:
                    ui.label(t('Abrir controle →')).classes('link').on('click', lambda: ui.navigate.to('/aprovacoes'))
            if atual and atual['aprovacoes']:
                fluxo(atual)
            else:
                ui.label(t('O controle começa quando a vaga chega em “Proposta e aprovações”.')).classes('muted text-[13px] mt-2')
        with ui.row().classes('card p-4 w-full no-wrap mt-4 kpi').style('background:#f1f0fd').on(
                'click', lambda: ui.navigate.to('/relatorios')):
            with ui.element('div').classes('icbox').style('background:#e4e1fb'):
                ui.icon('bar_chart', color='indigo-7')
            with ui.column().classes('gap-1'):
                ui.label(t('Acompanhe indicadores e análises completas do processo.')).classes('text-[13px]')
                ui.label(t('Abrir relatórios →')).classes('link')
    with ui.element('div').classes('w-full grid gap-4 grid-cols-1 xl:grid-cols-[minmax(0,1fr)_320px]'):
        with ui.column().classes('min-w-0 gap-4'):
            corpo()
        with ui.column().classes('gap-0'):
            lateral()
def entrar_teams(e):
    if e['teams'].startswith('https://teams.microsoft.com/'):
        ui.navigate.to(e['teams'], new_tab=True)
    else:
        ui.notify(t('Link do Teams não cadastrado. Edite a entrevista em Entrevistas.'), type='warning')
def fluxo(v):
    pend = next((i for i, a in enumerate(v['aprovacoes']) if not a['ok']), None)
    for i, a in enumerate(v['aprovacoes']):
        atual = i == pend and v['etapa'] == E_PROPOSTA
        estilo = 'background:#4f46e5;color:#fff' if a['ok'] else 'background:#c26c00;color:#fff' if atual else 'background:#eef0f7;color:#1f1d3a'
        with ui.row().classes('no-wrap mt-3 items-start'):
            ui.label('✓' if a['ok'] else str(i + 1)).classes('num').style(estilo + ';width:30px;height:30px')
            with ui.column().classes('gap-0'):
                ui.label(a['papel']).classes('font-semibold text-[14px]')
                ui.label(a['pessoa']).classes('muted text-[13px]')
                st = t('Aprovado no Approvals em {data}', data=fmt(a['data'])) if a['ok'] else t('Aguardando no Approvals') if atual else t('Pendente')
                ui.label(st).classes('text-[12px]').style('color:#c26c00' if atual else 'color:#6b6a85')
def confirmar_aprov(holder, v, depois):
    if negar('vaga.aprovar', v):
        return
    if not ativa(v):
        ui.notify(t('Vaga em espera ou cancelada: reative antes de registrar aprovações.'), type='warning')
        return
    pend = next((a for a in v['aprovacoes'] if not a['ok']), None)
    if not pend:
        return
    papel_ini = pend['papel']
    def go():
        atual = next((a for a in v['aprovacoes'] if not a['ok']), None) if v in VAGAS else None
        if v not in VAGAS or v['etapa'] != E_PROPOSTA or not ativa(v) or not atual or atual['papel'] != papel_ini:
            _avisar(t('O controle desta vaga mudou enquanto a confirmação estava aberta. Nada foi registrado.'), 'warning')
            depois()
            return
        papel = registrar_aprovacao(v)
        if papel:
            fim = '' if aprov_pendentes(v) else t(' Todas registradas: mova o candidato para “Contratado” e conclua a vaga.')
            ui.notify(t('Aprovação de {papel} registrada.{fim}', papel=papel, fim=fim), type='positive', multi_line=True)
        depois()
    dlg_confirmar(holder, t('Registrar aprovação'),
                  t('Confirmar que “{papel}” ({pessoa}) já aprovou a contratação para {titulo} no Approvals?\nEste registro é apenas um controle interno do RH.', papel=pend['papel'], pessoa=pend['pessoa'], titulo=v['titulo']), t('Registrar'), go)
 