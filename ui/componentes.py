"""Componentes visuais compartilhados (layout, kpi, pills, tabelas).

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
# Componentes visuais compartilhados
# =====================================================================
def pill(etapa):
    bg, fg = COR_ETAPA[etapa - 1]
    with ui.element('span').classes('pill').style(f'background:{bg};color:{fg}') as p:
        ui.element('span').classes('dot').style(f'background:{fg}')
        ui.label(t(ETAPAS[etapa - 1]))
    return p
def sit_pill(v):
    """Selo de situação (só aparece se a vaga estiver em espera ou cancelada)."""
    if ativa(v) or (concluida(v) and not cancelada(v)):
        return
    bg, fg, ic = COR_SIT[sit(v)]
    with ui.element('span').classes('pill').style(f'background:{bg};color:{fg}') as p:
        ui.icon(ic).classes('text-[14px]')
        ui.label(t(SITUACOES[sit(v)]))
    if v.get('motivo_situacao'):
        p.tooltip(v['motivo_situacao'])
def status_pill_cand(c):
    if cand_ativo(c):
        return
    bg, fg = COR_ST[c['status']]
    p = ui.label(t(STATUS_CAND[c['status']])).classes('pill').style(f'background:{bg};color:{fg}')
    if c.get('motivo_saida'):
        p.tooltip(c['motivo_saida'])
def avatar(nome):
    return ui.label(iniciais(nome)).classes('av').style(f'background:{cor_av(nome)}')
def layout(ativo, titulo=None):
    """Cabeçalho, menu lateral e rodapé comuns. Retorna um container para diálogos."""
    ui.add_head_html(CSS)
    ui.colors(primary='#4f46e5')
    titulo = titulo or f'Recrutamento & Seleção | {ROTULO[ativo]}'
    titulo = ' | '.join(t(p) for p in titulo.split(' | '))  # v0.32: cada parte do título é traduzida
    script_inatividade()
    badges = {'solicitacoes': sum(v['etapa'] <= E_VALIDACAO and ativa(v) for v in VG()),
              'aprovacoes': sum(v['etapa'] == E_PROPOSTA and ativa(v) and aprov_pendentes(v) > 0 for v in VG()),
              'entrevistas': sum(e['data'] == hoje() for e in ES())}
    drawer = ui.left_drawer(value=True).classes('bg-white border-r border-[#e6e8f0] p-2').props('width=290 behavior=desktop no-swipe-open no-swipe-close')
    with drawer:
        ocultos = {'relatorios': not pode('relatorios'), 'cadastros': not pode('admin.cadastros'),
                   'acessos': not pode('admin.cadastros'), 'listas': not pode('admin.cadastros')}
        for chave, icone, rotulo, destino, secao in MENU:
            if ocultos.get(chave):
                continue
            if secao:
                ui.label(t(secao)).classes('nav-sec')
            on = chave == ativo
            with ui.element('div').classes('nav-item' + (' nav-on' if on else '')).on(
                    'click', lambda d=destino: ui.navigate.to(d)):
                ui.icon(icone).classes('nav-ic')
                ui.label(t(rotulo)).classes('nav-lbl')
                if badges.get(chave):
                    ui.label(str(badges[chave])).classes('nav-badge')
    with ui.header().classes('bg-white text-[#1f1d3a] items-center px-4 py-3 border-b border-[#e6e8f0] gap-3'):
        with ui.element('div').classes('icbox').style('background:linear-gradient(135deg,#6d5dfc,#8b5cf6);width:48px;height:48px'):
            ui.icon('groups', color='white').classes('text-3xl')
        with ui.column().classes('gap-0'):
            ui.label(titulo).classes('text-[21px] font-bold leading-tight')
            ui.label(t('Central de RH • MCB - HR&GA')).classes('muted text-sm')
        ui.space()
        if sessao():
            busca_global()  # v0.25: busca única (vagas, REQ e candidatos)
        ui.space()
        seletor_idioma()  # v0.31: Português / English
        u = sessao()
        if u:
            sino(u)
            with ui.button().props('flat no-caps'):
                with ui.row().classes('items-center gap-2 no-wrap'):
                    avatar(u['nome'])
                    with ui.column().classes('gap-0 items-start max-sm:hidden'):
                        ui.label(u['nome']).classes('text-[13px] font-semibold text-[#1f1d3a]')
                        ui.label(perfil_info(u['perfil'])['nome'] + (f" • {u['departamento']}" if escopo_depto(u) else '')
                                 ).classes('muted text-[11px]')
                with ui.menu():
                    ui.menu_item(t('Trocar senha'), lambda: ui.navigate.to('/trocar-senha'))
                    ui.menu_item(t('Sair'), sair)
    with ui.footer().classes('bg-white text-[#6b6a85] text-xs px-6 py-2 border-t border-[#e6e8f0] items-center gap-3'):
        ui.label(t('Integrações previstas:'))
        for n in ['Teams', 'SharePoint', 'Outlook', 'Approvals', 'Power BI']:
            ui.label(f'• {n}')
        ui.space()
        rodape_creditos()
    return ui.element('div')  # container estável para diálogos
VERSAO = 'v0.37'
# Créditos fixos do portal: lidos e conferidos ao iniciar. Se core/_creditos.py for alterado
# ou removido, o aplicativo não sobe (CreditosAlterados).
from core._creditos import creditos as _creditos
_CREDITOS = _creditos()
def rodape_creditos():
    c = _creditos()  # confere de novo a cada página
    with ui.row().classes('items-center gap-1 no-wrap'):
        ui.label(f"{c['equipe']} |")
        ui.link(c['nome'], f"mailto:{c['email']}").classes('text-[#3f51b5] no-underline hover:underline').tooltip(c['email'])
        ui.label(f'| {VERSAO}')
def titulo_secao(titulo, sub, botao=None):
    with ui.row().classes('w-full items-end gap-3') as r:
        with ui.column().classes('gap-0'):
            ui.label(t(titulo)).classes('text-[28px] font-bold')
            if sub:
                ui.label(t(sub)).classes('muted')
        ui.space()
        if botao:
            texto, acao_btn = botao
            ui.button(t(texto), icon='add', on_click=acao_btn).props('no-caps unelevated color=indigo-7')
    return r
def kpi(icone, cor, fundo, rotulo, valor, link, destino, ativo=False):
    """destino: rota (str) ou função chamada no clique."""
    acao_kpi = destino if callable(destino) else (lambda: ui.navigate.to(destino))
    with ui.element('div').classes('card kpi p-4 flex gap-3 w-full' + (' kpi-on' if ativo else '')).style(
            f'background:{fundo}').on('click', acao_kpi):
        with ui.element('div').classes('icbox').style(f'background:{cor}1f'):
            ui.icon(icone).style(f'color:{cor}').classes('text-2xl')
        with ui.column().classes('gap-0 min-w-0'):
            ui.label(rotulo).classes('text-[13px]')
            ui.label(str(valor)).classes('text-[30px] font-bold leading-tight')
            ui.label(f'{link}  →').classes('link mt-2')
def grade(n, minimo=170):
    return ui.element('div').classes('w-full grid gap-3').style(
        f'grid-template-columns:repeat(auto-fit,minmax({minimo}px,1fr))' if n is None else
        f'grid-template-columns:repeat({n},minmax(0,1fr))')
def tabela(colunas, larguras):
    caixa = ui.element('div').classes('w-full overflow-x-auto')
    with caixa:
        g = ui.element('div').classes('min-w-[760px]').style(f'display:grid;grid-template-columns:{larguras}')
        with g:
            for h in colunas:
                ui.label(h).classes('th')
    return g
def vazio(texto):
    with ui.column().classes('w-full items-center py-8 gap-2'):
        ui.icon('inbox', color='grey-5').classes('text-4xl')
        ui.label(texto).classes('muted')
 