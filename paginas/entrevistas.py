"""Lista de entrevistas.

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
@ui.page('/entrevistas')
def pg_entrevistas(filtro: str = 'proximas'):
    if (r := guarda(None)) is not None:
        return r
    holder = layout('entrevistas')
    st = dict(filtro=filtro if filtro in ('hoje', 'semana', 'proximas', 'semlink', 'minhas', 'parecer', 'todas') else 'proximas')
    def atualizar(_=None):
        corpo.refresh()
    def editar_link(e):
        if negar('entrevista.gerenciar', vaga(cand(e['cand_id'])['vaga_id'])):
            return
        versao_ini = e.get('versao')
        d, card = novo_dialogo(holder, t('Link da reunião do Teams'), 520)
        with card:
            inp = ui.input(t('Link'), value=e['teams'], placeholder='https://teams.microsoft.com/...').classes('w-full').props('outlined')
        def salvar():
            lk = (inp.value or '').strip()
            if lk and not lk.startswith('https://teams.microsoft.com/'):
                ui.notify(t('O link deve começar com https://teams.microsoft.com/'), type='warning')
                return
            if desatualizado(e, ENTREVISTAS, versao_ini):
                d.close()
                atualizar()
                return
            e['teams'] = lk
            if not gravar('ent', e):
                d.close()
                atualizar()
                return
            c = cand(e['cand_id'])
            log(f"Link do Teams atualizado: {c['nome']} ({fmt(e['data'])})", c['vaga_id'])
            d.close()
            ui.notify(t('Link atualizado.'), type='positive')
            atualizar()
        botoes(d, card, t('Salvar'), salvar)
        d.open()
    def cancelar(e):
        c = cand(e['cand_id'])
        if negar('entrevista.gerenciar', vaga(c['vaga_id'])):
            return
        def go():
            if e not in ENTREVISTAS:
                return
            if not excluir('ent', e):
                atualizar()
                return
            enfileirar_cancelamento(e)
            ENTREVISTAS.remove(e)
            log(f"Entrevista cancelada: {c['nome']} ({fmt(e['data'])})", c['vaga_id'])
            atualizar()
        dlg_confirmar(holder, t('Cancelar entrevista'), t('Cancelar a entrevista de {nome} em {fmt} às {inicio}?', nome=c['nome'], fmt=fmt(e['data']), inicio=e['inicio']),
                      t('Cancelar entrevista'), go)
    @ui.refreshable
    def corpo():
        titulo_secao(t('Entrevistas'), t('Agenda de entrevistas dos processos seletivos.'),
                     ('Agendar entrevista', lambda: dlg_entrevista(holder, atualizar)) if pode('entrevista.gerenciar') else None)
        h = hoje()
        grupos = {
            'hoje': [e for e in ES() if e['data'] == h],
            'semana': entrevistas_semana(),
            'proximas': entrevistas_futuras(),
            'semlink': [e for e in entrevistas_futuras() if not e['teams']],
            'todas': list(ES()),
            'minhas': [e for e in entrevistas_futuras() if sessao() and sessao()['id'] in (e.get('entrevistadores') or [])],
            'parecer': sorted((e for e in ES() if ja_ocorreu(e) and not pareceres_de(e)
                               and cand(e['cand_id']) and cand_ativo(cand(e['cand_id']))), key=lambda e: (e['data'], e['inicio'])),
        }
        with ui.row().classes('w-full items-center gap-2'):
            ui.button(t('Nova reunião no Teams'), icon='video_call',
                      on_click=lambda: ui.navigate.to('https://teams.microsoft.com/l/meeting/new', new_tab=True)).props('outline no-caps dense color=indigo-7')
            if PARAM.get('bookings_pagina'):
                ui.button(t('Página do Bookings'), icon='event_available',
                          on_click=lambda: ui.navigate.to(PARAM['bookings_pagina'], new_tab=True)).props('outline no-caps dense color=indigo-7')
            ui.button(t('Calendário da semana'), icon='view_week',
                      on_click=lambda: ui.navigate.to('/entrevistas/semana')).props('outline no-caps dense color=indigo-7')
            ui.button(t('Exportar para o calendário (.ics)'), icon='calendar_month',
                      on_click=lambda: baixar_ics(grupos[st['filtro']])).props('outline no-caps dense color=indigo-7')
            ui.label(t('Agenda: ') + t(MODOS_AGENDA.get(PARAM.get('agenda_modo') or 'manual', 'Manual')) + ('' if integracao_ativa() or (PARAM.get('agenda_modo') or 'manual') == 'manual' else t(' (inativa: falta o segredo)'))
                     ).classes('muted text-xs')
            ui.space()
            if pode('admin.cadastros'):
                ui.button(t('Integração Teams / Bookings'), icon='settings',
                          on_click=lambda: dlg_integracao(holder, atualizar)).props('flat no-caps dense color=indigo-7')
        filtrar = lambda f: (st.update(filtro=f), corpo.refresh())
        with grade(None, 200):
            kpi('today', COR_RECR, '#fff', t('Hoje'), len(grupos['hoje']), t('Filtrar'), lambda: filtrar('hoje'), st['filtro'] == 'hoje')
            kpi('date_range', COR_RECR, '#fff', t('Nesta semana'), len(grupos['semana']), t('Filtrar'), lambda: filtrar('semana'), st['filtro'] == 'semana')
            kpi('event_available', COR_CONC, '#fff', t('Próximas'), len(grupos['proximas']), t('Filtrar'), lambda: filtrar('proximas'), st['filtro'] == 'proximas')
            kpi('link_off', COR_APROV, '#fff', t('Sem link do Teams'), len(grupos['semlink']), t('Completar links'),
                lambda: filtrar('semlink'), st['filtro'] == 'semlink')
            kpi('person', COR_RECR, '#fff', t('Minhas entrevistas'), len(grupos['minhas']), t('Filtrar'),
                lambda: filtrar('minhas'), st['filtro'] == 'minhas')
            kpi('rate_review', COR_APROV, '#fff', t('Pareceres pendentes'), len(grupos['parecer']), t('Registrar'),
                lambda: filtrar('parecer'), st['filtro'] == 'parecer')
        rotulos = {'hoje': 'de hoje', 'semana': 'desta semana', 'proximas': 'próximas', 'semlink': 'sem link do Teams',
                   'minhas': 'em que você é entrevistador', 'parecer': 'que já aconteceram e ainda não têm parecer',
                   'todas': 'todas, incluindo passadas'}
        with ui.row().classes('items-center gap-2'):
            ui.label(t('Exibindo entrevistas {v}', v=t(rotulos[st['filtro']]))).classes('muted text-[13px]')
            if st['filtro'] != 'todas':
                ui.button(t('Ver todas (incluindo passadas)'), on_click=lambda: filtrar('todas')).props('flat dense no-caps color=indigo-7')
        lista = sorted(grupos[st['filtro']], key=lambda e: (e['data'], e['inicio']))
        if not lista:
            with ui.element('div').classes('card w-full'):
                vazio(t('Nenhuma entrevista neste filtro.'))
            return
        dias = sorted({e['data'] for e in lista})
        for dia in dias:
            rot = t('Hoje') if dia == h else t('Amanhã') if dia == h + timedelta(days=1) else ''
            ui.label(f"{t(DIAS[dia.weekday()])} • {fmt(dia)}" + (f'  ({rot})' if rot else '')).classes(
                'font-bold mt-2' + (' muted' if dia < h else ''))
            for e in [x for x in lista if x['data'] == dia]:
                c = cand(e['cand_id'])
                v = vaga(c['vaga_id'])
                with ui.row().classes('card p-3 w-full items-center no-wrap gap-3' + (' opacity-60' if dia < h else '')):
                    ui.label(f"{e['inicio']}\n{e['fim']}").classes('font-semibold text-center whitespace-pre text-[13px] w-14')
                    avatar(c['nome'])
                    with ui.column().classes('gap-0 flex-1 min-w-0'):
                        with ui.row().classes('items-center gap-2'):
                            ui.label(c['nome']).classes('font-semibold')
                            status_pill_cand(c)
                        ui.label(f"{v['titulo']} • {v['area']}  |  {t(e['tipo'])}").classes('muted text-[13px]')
                        ui.label(' • '.join(x for x in [
                            t('Entrevistadores: ') + (', '.join(nomes_entrevistadores(e)) or t('a definir')),
                            t(MODALIDADES.get(e.get('modalidade') or 'teams', '')) + (f": {e['local']}" if e.get('local') else ''),
                            (t('{n} parecer(es)', n=len(pareceres_de(e))) if pareceres_de(e) else (t('Parecer pendente') if ja_ocorreu(e) else '')),
                            (t('Sincronizando com ') + PARAM['agenda_modo'].title() if integracao_ativa() and not e['teams']
                             and (e.get('modalidade') or 'teams') == 'teams' else '')] if x)).classes('muted text-[12px]')
                    if e['teams']:
                        ui.badge(t('Link ok'), color='green-1', text_color='green-9')
                    else:
                        ui.badge(t('Sem link'), color='orange-1', text_color='orange-9')
                    ui.button(t('Entrar no Teams'), on_click=lambda e=e: entrar_teams(e)).props('no-caps outline dense color=indigo-7')
                    with ui.button(icon='more_vert').props('flat dense round'):
                        with ui.menu():
                            if cand_ativo(c):
                                ui.menu_item(t('Reagendar'), lambda e=e: dlg_entrevista(holder, atualizar, ent=e))
                            if pode_parecer(e):
                                ui.menu_item(t('Registrar parecer'), lambda e=e: dlg_parecer(holder, e, atualizar))
                            ui.menu_item(t('Adicionar ao meu calendário (.ics)'), lambda e=e: baixar_ics([e], f"entrevista_{e['id']}.ics"))
                            ui.menu_item(t('Editar link do Teams'), lambda e=e: editar_link(e))
                            ui.menu_item(t('Cancelar entrevista'), lambda e=e: cancelar(e))
    with ui.column().classes('w-full gap-3'):
        corpo()
 