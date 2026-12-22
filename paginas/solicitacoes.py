"""Solicitações de vaga.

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
# PÁGINA — Solicitações de vaga
# =====================================================================
@ui.page('/solicitacoes')
def pg_solicitacoes():
    if (r := guarda(None)) is not None:
        return r
    holder = layout('solicitacoes')
    st = dict(aba=E_RECEBIDA)
    def atualizar(_=None):
        corpo.refresh()
    @ui.refreshable
    def corpo():
        titulo_secao(t('Solicitações de vaga'), t('Requisições já aprovadas no Approvals, em análise pelo RH. '
                     'Depois da validação, a vaga segue para Vagas em andamento.'),
                     ('Registrar solicitação', lambda: dlg_vaga(holder, atualizar)) if pode('vaga.criar') else None)
        with ui.row().classes('gap-2'):
            for n in (E_RECEBIDA, E_VALIDACAO):
                q = sum(v['etapa'] == n and em_andamento(v) for v in VG())
                ui.button(f'{n}. {t(ETAPAS[n - 1])} ({q})', on_click=lambda n=n: (st.update(aba=n), corpo.refresh())).props(
                    'no-caps rounded ' + ('unelevated color=indigo-7' if st['aba'] == n else 'outline color=indigo-7'))
            q3 = sum(v['etapa'] == E_ABERTURA and em_andamento(v) for v in VG())
            ui.button(f'{E_ABERTURA}. {t(ETAPAS[E_ABERTURA - 1])} ({q3})', on_click=lambda: ui.navigate.to('/ats')).props(
                'no-caps rounded flat color=grey-8 icon-right=arrow_forward')
        lista = sorted((v for v in VG() if v['etapa'] == st['aba'] and em_andamento(v)),
                       key=lambda v: (not ativa(v), v['solicitacao']), reverse=False)
        lista.sort(key=lambda v: (not ativa(v), -v['solicitacao'].toordinal()))
        if not lista:
            with ui.element('div').classes('card w-full'):
                vazio(t('Nenhuma solicitação nesta etapa.'))
            return
        with grade(None, 330):
            for v in lista:
                feitos = sum(v['checklist'][:3])
                with ui.element('div').classes('card p-4 flex flex-col gap-2' + ('' if ativa(v) else ' opacity-80')):
                    with ui.row().classes('w-full items-center no-wrap'):
                        with ui.element('div').classes('icbox').style('background:#eef0ff;width:40px;height:40px'):
                            ui.icon(ICONES.get(v['area'], 'work_outline'), color='indigo-6')
                        with ui.column().classes('gap-0 flex-1'):
                            ui.label(v['titulo']).classes('font-bold text-[16px]')
                            ui.label(f"{codigo(v)} • {v['area']}").classes('muted text-xs')
                        sit_pill(v)
                    with ui.element('div').classes('grid text-[13px] gap-1').style('grid-template-columns:120px 1fr'):
                        for k, val in [('Solicitante', v['solicitante']), ('Registrada em', fmt(v['solicitacao'])),
                                       ('Motivo', t(v['motivo'] or '')), ('Responsável RH', v['responsavel'] or t('A definir'))]:
                            ui.label(t(k)).classes('muted')
                            ui.label(val)
                    ui.label(t('Checklist obrigatório: {feitos}/3', feitos=feitos)).classes('text-xs muted')
                    ui.linear_progress(value=feitos / 3, show_value=False, color='indigo-5')
                    with ui.row().classes('w-full justify-end gap-1 mt-1'):
                        ui.button(t('Detalhes'), on_click=lambda v=v: ui.navigate.to(f"/?vaga_sel={v['id']}")).props('flat no-caps dense color=indigo-7')
                        ui.button(t('Editar'), on_click=lambda v=v: dlg_vaga(holder, atualizar, v)).props('flat no-caps dense color=indigo-7')
                        if ativa(v):
                            ui.button(t(rotulo_botao(v)), icon='arrow_forward', on_click=lambda v=v: executar_acao(holder, v, atualizar)).props(
                                'no-caps dense unelevated color=indigo-7')
                        elif pode('vaga.etapa', v):
                            ui.button(t('Reativar'), icon='play_arrow', on_click=lambda v=v: dlg_situacao(holder, v, SIT_ATIVA, atualizar)).props(
                                'no-caps dense outline color=indigo-7')
    with ui.column().classes('w-full gap-4'):
        corpo()
 