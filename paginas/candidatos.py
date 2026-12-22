"""Lista de candidatos.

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
# PÁGINA — Candidatos
# =====================================================================
# Chaves de ordenação da lista de candidaturas (v0.26)
ORD_CANDIDATURAS = {
    'candidato': lambda c: (chave_texto(c['nome']), c['id'] or 0),
    'vaga': lambda c: (chave_texto((vaga(c['vaga_id']) or {}).get('titulo', '')), chave_texto(c['nome'])),
    'etapa': lambda c: (c['col'], 0 if cand_ativo(c) else 1, chave_texto(c['nome'])),
    'data': lambda c: (c['data'] or date.min, chave_texto(c['nome'])),
}
@ui.page('/candidatos')
def pg_candidatos(col: int | None = None, status: str = 'Ativos', modo: str = 'candidaturas'):
    if (r := guarda(None)) is not None:
        return r
    holder = layout('candidatos')
    registrar_acesso('consulta', 'Lista de candidatos')
    filtros_st = {'Ativos': lambda c: cand_ativo(c), 'Encerrados': lambda c: not cand_ativo(c),
                  'Reprovados': lambda c: c.get('status') == ST_REPROVADO,
                  'Desistentes': lambda c: c.get('status') == ST_DESISTENTE, 'Todos': lambda c: True}
    st = dict(modo=modo if modo in ('candidaturas', 'pessoas') else 'candidaturas',
              busca='', vaga='Todas', col=col if col in range(5) else 'Todas',
              ord=estado_tabela('data', True), ord_p=estado_tabela('nome'),
              status=status if status in filtros_st else 'Ativos')
    def atualizar(_=None):
        corpo.refresh()
    def filtrar(**kw):  # qualquer filtro novo volta para a primeira página
        st.update(kw)
        st['ord']['pag'] = 1
        st['ord_p']['pag'] = 1
        corpo.refresh()
    titulo_secao(t('Candidatos'), t('Candidaturas por vaga e banco de talentos (um cadastro único por pessoa).'),
                 ('Novo candidato', lambda: dlg_candidato(holder, atualizar)) if pode('cand.gerenciar') else None)
    with ui.row().classes('w-full items-center gap-2 mt-3'):
        ui.input(placeholder=t('Buscar por nome, vaga ou competência'), on_change=lambda e: filtrar(busca=e.value or '')
                 ).props('outlined dense clearable debounce=300').classes('w-72 bg-white')
        opcoes_vaga = {'Todas': t('Todas')}
        opcoes_vaga.update({v['id']: f"{v['titulo']} • {codigo(v)}" for v in sorted(VG(), key=lambda v: v['titulo'])
                            if any(c['vaga_id'] == v['id'] for c in CS())})
        ui.select(opcoes_vaga, value='Todas', label=t('Vaga'),
                  on_change=lambda e: filtrar(vaga=e.value)).props('outlined dense').classes('w-60 bg-white')
        sel_col = ui.select({'Todas': t('Todas'), **{i: t(c[0]) for i, c in enumerate(COLUNAS)}}, value=st['col'], label=t('Etapa da candidatura'),
                            on_change=lambda e: filtrar(col=e.value)).props('outlined dense').classes('w-48 bg-white')
        ui.select({k: t(k) for k in filtros_st}, value=st['status'], label=t('Status'),
                  on_change=lambda e: filtrar(status=e.value)).props('outlined dense').classes('w-36 bg-white')
    @ui.refreshable
    def corpo():
        termo = st['busca'].lower()
        with ui.row().classes('gap-2 mt-3'):
            for k, rot in (('candidaturas', t('Candidaturas')), ('pessoas', t('Banco de talentos ({n} pessoas)', n=len(PS())))):
                ui.button(rot, on_click=lambda k=k: filtrar(modo=k)).props(
                    'no-caps rounded ' + ('unelevated color=indigo-7' if st['modo'] == k else 'outline color=indigo-7'))
        if st['modo'] == 'pessoas':
            ui.label(t('No banco de talentos valem só a busca por nome, e-mail ou competência.')).classes('muted text-xs')
            tabela_pessoas(termo, st['ord_p'], corpo.refresh)
            return
        lista = [c for c in CS()
                 if filtros_st[st['status']](c)
                 and (not termo or termo in f"{c['nome']} {vaga(c['vaga_id'])['titulo']} {' '.join(c['tags'])}".lower())
                 and (st['vaga'] == 'Todas' or c['vaga_id'] == st['vaga'])
                 and (st['col'] == 'Todas' or c['col'] == st['col'])]
        lista = ordenar(lista, st['ord'], ORD_CANDIDATURAS)
        pagina, total, paginas = paginar(lista, st['ord'])
        base = [c for c in CS() if filtros_st[st['status']](c)]
        with grade(None, 160).classes('mt-3'):
            for i, (nome, cor) in enumerate(COLUNAS):
                with ui.element('div').classes('card kpi p-3' + (' kpi-on' if st['col'] == i else '')).style(f'background:{cor}').on(
                        'click', lambda i=i: sel_col.set_value('Todas' if st['col'] == i else i)):
                    ui.label(t(nome)).classes('text-[13px]')
                    ui.label(str(sum(c['col'] == i for c in base))).classes('text-[26px] font-bold')
        with ui.element('div').classes('card p-4 w-full mt-3'):
            g = tabela_ord([(t('Candidato'), 'candidato'), (t('Vaga'), 'vaga'), (t('Etapa'), 'etapa'), (t('Competências'), None),
                              (t('Atualizado em'), 'data'), ('', None)], '1.6fr 1.8fr 1.3fr 1.8fr 1fr 44px', st['ord'], corpo.refresh)
            with g:
                for c in pagina:
                    v = vaga(c['vaga_id'])
                    with ui.element('div').classes('contents row-hover'):
                        with ui.element('div').classes('td gap-2'):
                            avatar(c['nome'])
                            with ui.column().classes('gap-0'):
                                ui.label(c['nome']).classes('link text-[14px]').on('click', lambda c=c: abrir_ficha(c))
                                ui.label(email_cand(c)).classes('muted text-xs')
                        if v['etapa'] in RECRUTAMENTO and not cancelada(v):
                            ui.label(f"{v['titulo']} • {v['area']}").classes('td link').on('click', lambda v=v: ui.navigate.to(f"/ats?vaga_id={v['id']}"))
                        else:
                            ui.label(f"{v['titulo']} • {v['area']}").classes('td')
                        with ui.element('div').classes('td gap-1 flex-wrap'):
                            ui.label(t(COLUNAS[c['col']][0]))
                            status_pill_cand(c)
                        with ui.element('div').classes('td flex-wrap'):
                            for tg in c['tags']:
                                ui.label(tg).classes('tag')
                        ui.label(fmt(c['data'])).classes('td')
                        with ui.element('div').classes('td'):
                            with ui.button(icon='more_horiz').props('flat dense round'):
                                menu_candidato(holder, c, atualizar)
            if not lista:
                vazio(t('Nenhum candidato encontrado.'))
            rodape_paginacao(st['ord'], total, paginas, corpo.refresh, t('candidatura(s)'))
    corpo()
 