"""Controle das aprovações da contratação.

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
# PÁGINA — Aprovações da contratação (controle; oficial no Approvals)
# =====================================================================
@ui.page('/aprovacoes')
def pg_aprovacoes():
    if (r := guarda(None)) is not None:
        return r
    holder = layout('aprovacoes')
    abertos = set()  # vagas expandidas
    def alternar(vid):
        abertos.symmetric_difference_update({vid})
        corpo.refresh()
    def acoes_aprov(v, ok, total):
        ui.button(t('Painel da vaga'), on_click=lambda v=v: ui.navigate.to(f"/ats?vaga_id={v['id']}")).props('flat no-caps dense color=indigo-7')
        if not pode('vaga.aprovar', v):
            return
        if not ativa(v):
            if pode('vaga.etapa', v):
                ui.button(t('Reativar vaga'), icon='play_arrow',
                          on_click=lambda v=v: dlg_situacao(holder, v, SIT_ATIVA, atualizar)).props('outline no-caps dense color=indigo-7')
            return
        ui.button(t('Reiniciar'), on_click=lambda v=v: reiniciar(v)).props('outline no-caps dense color=indigo-7')
        if ok < total:
            ui.button(t('Registrar aprovação'), icon='check',
                      on_click=lambda v=v: confirmar_aprov(holder, v, atualizar)).props('unelevated no-caps dense color=indigo-7')
        else:
            ui.button(t('Concluir vaga'), icon='skip_next',
                      on_click=lambda v=v: tentar_avancar(holder, v, atualizar)).props('unelevated no-caps dense color=green-8')
    def atualizar(_=None):
        corpo.refresh()
    def reiniciar(v):
        if negar('vaga.aprovar', v):
            return
        def go():
            if v not in VAGAS or v['etapa'] != E_PROPOSTA:
                _avisar(t('Esta vaga não está mais em Proposta. Nada foi alterado.'), 'warning')
                atualizar()
                return
            if reiniciar_aprovacoes(v):
                ui.notify(t('Controle de {titulo} reiniciado.', titulo=v['titulo']))
            atualizar()
        dlg_confirmar(holder, t('Reiniciar controle'), t('Reiniciar o controle de aprovações de {titulo}? Use quando a proposta for refeita e o fluxo recomeçar no Approvals.', titulo=v['titulo']), t('Reiniciar'), go)
    @ui.refreshable
    def corpo():
        titulo_secao(t('Aprovações da contratação'), '')
        with ui.row().classes('card p-3 w-full items-center no-wrap').style('background:#fffaf2'):
            ui.icon('info', color='orange-8')
            ui.label(AVISO_APROV).classes('text-[13px]')
        lista = [v for v in VG() if v['etapa'] == E_PROPOSTA and em_andamento(v)]
        for v in lista:  # garante o controle (ex.: vagas migradas) e nomes atualizados
            mudou = False
            if not v['aprovacoes']:
                montar_aprovacoes(v)
                mudou = True
            mudou = sincronizar_pendentes(v) or mudou
            if mudou:
                gravar('vaga', v)
        lista = [v for v in VG() if v['etapa'] == E_PROPOSTA and em_andamento(v)]
        lista.sort(key=lambda v: not ativa(v))
        if not lista:
            with ui.element('div').classes('card w-full'):
                vazio(t('Nenhuma vaga em proposta no momento.'))
                with ui.row().classes('w-full justify-center pb-4'):
                    ui.button(t('Ver vagas em andamento'), on_click=lambda: ui.navigate.to('/ats')).props('flat no-caps color=indigo-7')
        with ui.column().classes('w-full gap-2'):
            for v in lista:
                ok = sum(a['ok'] for a in v['aprovacoes'])
                total = len(v['aprovacoes'])
                aberto = v['id'] in abertos
                pend = next((a for a in v['aprovacoes'] if not a['ok']), None)
                sel_c = selecionados(v)
                with ui.element('div').classes('card w-full' + ('' if ativa(v) else ' opacity-80')):
                    with ui.row().classes('w-full items-center no-wrap gap-3 px-4 py-3 cursor-pointer').on(
                            'click', lambda vid=v['id']: alternar(vid)):
                        ui.icon('expand_less' if aberto else 'expand_more', color='grey-7')
                        with ui.column().classes('gap-0 min-w-0').style('flex:1.3 1 0'):
                            ui.label(f"{v['titulo']} • {v['area']}").classes('font-bold text-[15px]')
                            ui.label(t('{codigo} • Candidato: ', codigo=codigo(v)) + (', '.join(c['nome'] for c in sel_c) or t('nenhum ativo em Proposta'))
                                     ).classes('muted text-xs')
                        with ui.column().classes('gap-0 min-w-0 max-lg:hidden').style('flex:1 1 0'):
                            ui.label((t('Próxima aprovação') if pend else t('Situação'))).classes('muted text-[11px]')
                            ui.label((f"{pend['papel']} — {pend['pessoa']}" if pend else t('Todas registradas'))).classes('text-[13px]')
                        with ui.row().classes('gap-1 no-wrap max-md:hidden'):
                            for a in v['aprovacoes']:
                                cor_p = '#2f6fde' if a['ok'] else ('#c26c00' if a is pend else '#e6e8f0')
                                ui.element('span').style(f'width:16px;height:6px;border-radius:3px;background:{cor_p}').tooltip(a['papel'])
                        sit_pill(v)
                        cor = ('#e3f6ea', '#1f9d55') if ok == total else ('#fdf0dc', '#c26c00')
                        ui.label(f'{ok}/{total}').classes('pill').style(f'background:{cor[0]};color:{cor[1]}')
                        with ui.row().classes('gap-1 no-wrap items-center').on('click.stop', lambda: None):
                            acoes_aprov(v, ok, total)
                    if aberto:
                        with ui.column().classes('w-full px-6 pb-4 gap-0').style('border-top:1px solid #f0f1f6'):
                            ui.label(t('Responsável RH: {v} • Registrada em {fmt}', v=(v['responsavel'] or t('A definir')), fmt=fmt(v['solicitacao']))
                                     ).classes('muted text-xs mt-3')
                            ui.label(t('Candidato: ') + (', '.join(f"{c['nome']} ({t(COLUNAS[c['col']][0])})" for c in sel_c) or t('nenhum ativo em Proposta'))).classes('text-[13px] mt-1')
                            fluxo(v)
        recentes = [h for h in HISTORICO if 'aprovação' in h['txt'] or 'aprovações' in h['txt']][:8]
        if recentes:
            with ui.element('div').classes('card p-4 w-full'):
                ui.label(t('Registros recentes')).classes('font-bold')
                for h in recentes:
                    ui.label(f"{h['quando'].strftime('%d/%m %H:%M')} — {h['txt']}").classes('text-[13px] mt-1')
    with ui.column().classes('w-full gap-4'):
        corpo()
 