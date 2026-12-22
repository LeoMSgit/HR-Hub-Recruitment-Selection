"""Relatórios.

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
# PÁGINA — Relatórios
# =====================================================================
@ui.page('/relatorios')
def pg_relatorios():
    if (r := guarda('relatorios')) is not None:
        return r
    holder = layout('relatorios')
    def exportar():
        if negar('relatorios'):
            return
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=';')
        w.writerow(['Código', 'Vaga', 'Departamento', 'Etapa', 'Situação', 'Motivo da situação', 'Solicitante', 'Responsável',
                    'Registro', 'Conclusão', 'Candidatos ativos', 'Reprovados', 'Desistentes'])
        for v in sorted(VG(), key=lambda v: v['id']):
            cs = cands_da_vaga(v['id'])
            w.writerow([codigo(v), v['titulo'], v['area'], ETAPAS[v['etapa'] - 1], SITUACOES[sit(v)], v.get('motivo_situacao') or '',
                        v['solicitante'], v['responsavel'], fmt(v['solicitacao']), fmt(v['conclusao']) if v['conclusao'] else '',
                        sum(cand_ativo(c) for c in cs), sum(c.get('status') == ST_REPROVADO for c in cs),
                        sum(c.get('status') == ST_DESISTENTE for c in cs)])
        dados, nome = buf.getvalue().encode('utf-8-sig'), f'vagas_{hoje():%Y%m%d}.csv'
        if hasattr(ui.download, 'content'):  # NiceGUI 2.14+ / 3.x
            ui.download.content(dados, nome)
        else:
            ui.download(dados, nome)
    with titulo_secao(t('Relatórios'), t('Indicadores calculados a partir dos dados do painel.')):
        ui.button(t('Exportar vagas (CSV)'), icon='download', on_click=exportar).props('outline no-caps color=indigo-7')
        ui.button(t('Relatório por período'), icon='date_range', on_click=lambda: ui.navigate.to('/relatorios/periodo')).props('outline no-caps color=indigo-7')
        ui.button(t('Histórico completo'), icon='history', on_click=lambda: ui.navigate.to('/historico')).props('outline no-caps color=indigo-7')
    andamento = [v for v in VG() if em_andamento(v)]
    contratados = sum(c['col'] == COL_CONTRATADO for c in CS_ativos())
    with grade(None, 200).classes('mt-2'):
        kpi('schedule', COR_CONC, '#fff', t('Tempo médio de contratação'), tempo_medio(), t('Ver vagas concluídas'), '/?status=Concluídas')
        kpi('work_outline', COR_RECR, '#fff', t('Vagas em andamento'), len(andamento), t('Ver vagas'), '/')
        kpi('groups', COR_RECR, '#fff', t('Candidatos ativos'), len(CS_ativos()), t('Ver candidatos'), '/candidatos')
        kpi('emoji_events', COR_CONC, '#fff', t('Candidatos contratados'), contratados, t('Ver contratados'), f'/candidatos?col={COL_CONTRATADO}')
    def barras(titulo, dados, cor):
        mx = max([n for _, n in dados] + [1])
        with ui.element('div').classes('card p-4'):
            ui.label(titulo).classes('font-bold mb-2')
            if not dados:
                ui.label(t('Sem dados.')).classes('muted text-[13px]')
            for nome, n in dados:
                with ui.row().classes('w-full items-center no-wrap gap-2 mt-2'):
                    ui.label(nome).classes('text-[13px] w-40 shrink-0')
                    with ui.element('div').classes('flex-1'):
                        ui.element('div').classes('barra').style(f'width:{n / mx * 100:.0f}%;min-width:{4 if n else 0}px;background:{cor}')
                    ui.label(str(n)).classes('font-semibold w-6 text-right')
    por_area = {}
    for v in andamento:
        por_area[v['area']] = por_area.get(v['area'], 0) + 1
    with grade(None, 360).classes('mt-2'):
        barras(t('Vagas por etapa (sem canceladas)'), [(t(e), sum(v['etapa'] == i and not cancelada(v) for v in VG())) for i, e in enumerate(ETAPAS, 1)], '#6366f1')
        barras(t('Situação das vagas'), [(t(SITUACOES[s]), sum(sit(v) == s and not concluida(v) for v in VG())) for s in SITUACOES]
               + [('Concluídas', sum(concluida(v) for v in VG()))], '#9a6700')
        barras(t('Vagas em andamento por departamento'), sorted(por_area.items(), key=lambda x: -x[1]), '#8b5cf6')
        barras(t('Funil de candidaturas (ativos)'), [(t(n), sum(c['col'] == i for c in CS_ativos())) for i, (n, _) in enumerate(COLUNAS)], '#2f6fde')
        barras(t('Candidatos por status'), [(t(STATUS_CAND[s]), sum((c.get('status') or ST_ATIVO) == s for c in CS())) for s in STATUS_CAND], '#b42318')
        barras(t('Vagas por responsável'), [(r, sum(v['responsavel'] == r for v in andamento)) for r in RESPONSAVEIS], '#1f9d55')
    with ui.element('div').classes('card p-4 w-full mt-2'):
        ui.label(t('Últimas alterações')).classes('font-bold')
        if not HISTORICO:
            ui.label(t('Nenhuma alteração registrada.')).classes('muted text-[13px] mt-1')
        for h in HISTORICO[:15]:
            ui.label(f"{h['quando'].strftime('%d/%m %H:%M')} — {h['txt']}").classes('text-[13px] mt-1')
 