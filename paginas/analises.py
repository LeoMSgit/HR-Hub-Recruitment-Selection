"""Relatório por período, calendário semanal e histórico com filtros (v0.21).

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
# ---------------------------------------------------------------------
# v0.21 — relatórios por período, calendário semanal e histórico com filtros
# ---------------------------------------------------------------------
def _data_ou(valor, padrao):
    try:
        return date.fromisoformat(valor) if valor else padrao
    except (TypeError, ValueError):
        return padrao
def _baixar_csv(linhas, nome):
    buf = io.StringIO()
    csv.writer(buf, delimiter=';').writerows(linhas)
    dados = buf.getvalue().encode('utf-8-sig')
    if hasattr(ui.download, 'content'):
        ui.download.content(dados, nome)
    else:
        ui.download(dados, nome)
def _media(xs):
    return t('{n} dias', n=f'{sum(xs) / len(xs):.0f}') if xs else '—'
@ui.page('/relatorios/periodo')
def pg_rel_periodo(de: str = '', ate: str = '', area: str = 'Todos'):
    """3.9: indicadores das vagas registradas no período (coorte por data de registro)."""
    if (r := guarda('relatorios')) is not None:
        return r
    holder = layout('relatorios', 'Recrutamento & Seleção | Relatório por período')
    st = dict(de=_data_ou(de, hoje() - timedelta(days=90)), ate=_data_ou(ate, hoje()),
              area=area if area in AREAS else 'Todos')
    def vagas_periodo():
        return [v for v in VG() if v.get('solicitacao') and st['de'] <= v['solicitacao'] <= st['ate']
                and (st['area'] == 'Todos' or v['area'] == st['area'])]
    def exportar_cands():
        if negar('relatorios'):
            return
        linhas = [['Candidato', 'E-mail', 'Vaga', 'Código', 'Departamento', 'Coluna', 'Status', 'Motivo da saída',
                   'Data da coluna', 'Proposta', 'Salário proposto', 'Início']]
        ids = {v['id'] for v in vagas_periodo()}
        for c in sorted((c for c in CS() if c['vaga_id'] in ids), key=lambda c: (c['vaga_id'], c['nome'])):
            v = vaga(c['vaga_id'])
            p = proposta(c) or {}
            linhas.append([c['nome'], email_cand(c), v['titulo'], codigo(v), v['area'], COLUNAS[c['col']][0],
                           STATUS_CAND.get(c.get('status') or ST_ATIVO, ''), c.get('motivo_saida') or '', fmt(c.get('data')),
                           STATUS_PROP.get(p.get('status'), '') if p else '',
                           moeda(p.get('salario')) if p.get('salario') is not None and pode('cand.dados', v) else '',
                           fmt(p.get('inicio')) if p.get('inicio') else ''])
        _baixar_csv(linhas, f"candidatos_{st['de']:%Y%m%d}_{st['ate']:%Y%m%d}.csv")
        registrar_acesso('exportacao', f"Candidatos: {len(linhas) - 1} registros ({fmt(st['de'])} a {fmt(st['ate'])})")
        log(f"Exportação de candidatos ({len(linhas) - 1} registros, {fmt(st['de'])} a {fmt(st['ate'])})")
    with titulo_secao(t('Relatório por período'), t('Vagas registradas no período e o andamento das suas candidaturas.')):
        ui.button(t('Exportar candidatos (CSV)'), icon='download', on_click=exportar_cands).props('outline no-caps color=indigo-7')
        ui.button(t('Voltar'), icon='arrow_back', on_click=lambda: ui.navigate.to('/relatorios')).props('flat no-caps color=indigo-7')
    with ui.row().classes('w-full items-center gap-2 mt-2'):
        i_de = ui.input(t('De'), value=st['de'].isoformat()).props('outlined dense type=date').classes('w-44')
        i_ate = ui.input(t('Até'), value=st['ate'].isoformat()).props('outlined dense type=date').classes('w-44')
        s_area = ui.select({'Todos': t('Todos'), **{x: x for x in AREAS}}, value=st['area'], label=t('Departamento')).props('outlined dense').classes('w-48')
        def aplicar():
            st['de'], st['ate'] = _data_ou(i_de.value, st['de']), _data_ou(i_ate.value, st['ate'])
            if st['de'] > st['ate']:
                st['de'], st['ate'] = st['ate'], st['de']
            st['area'] = s_area.value or 'Todos'
            corpo.refresh()
        ui.button(t('Aplicar'), icon='filter_alt', on_click=aplicar).props('unelevated no-caps color=indigo-9')
        for rot, dias in (('30 dias', 30), ('90 dias', 90), ('12 meses', 365)):
            ui.button(t(rot), on_click=lambda d=dias: (i_de.set_value((hoje() - timedelta(days=d)).isoformat()),
                                                    i_ate.set_value(hoje().isoformat()), aplicar())).props('flat dense no-caps color=indigo-7')
    @ui.refreshable
    def corpo():
        vs = vagas_periodo()
        ids = {v['id'] for v in vs}
        cs = [c for c in CS() if c['vaga_id'] in ids]
        concl = [v for v in vs if concluida(v) and v.get('conclusao')]
        with grade(None, 190).classes('mt-3'):
            kpi('assignment', COR_SOLIC, '#fff', t('Vagas registradas'), len(vs), t('no período'), lambda: None)
            kpi('emoji_events', COR_CONC, '#fff', t('Concluídas'), len(concl), t('das registradas'), lambda: None)
            kpi('cancel', '#b42318', '#fff', t('Canceladas'), sum(cancelada(v) for v in vs), t('das registradas'), lambda: None)
            kpi('schedule', COR_CONC, '#fff', t('Tempo médio até a conclusão'),
                _media([(v['conclusao'] - v['solicitacao']).days for v in concl]), t('registro → conclusão'), lambda: None)
            kpi('groups', COR_RECR, '#fff', t('Candidaturas'), len(cs), t('nessas vagas'), lambda: None)
        with ui.element('div').classes('w-full grid gap-3 mt-3').style('grid-template-columns:repeat(auto-fit,minmax(420px,1fr))'):
            # funil: quantos chegaram a cada coluna (o candidato reprovado fica na coluna em que parou)
            with ui.element('div').classes('card p-4'):
                ui.label(t('Taxa de passagem entre etapas do quadro')).classes('font-bold')
                ui.label(t('Candidatos que chegaram a cada coluna, em todas as situações.')).classes('muted text-xs mb-2')
                chegaram = [sum(1 for c in cs if c['col'] >= i) for i in range(len(COLUNAS))]
                if not cs:
                    ui.label(t('Sem candidaturas no período.')).classes('muted text-[13px]')
                for i, (nome, _) in enumerate(COLUNAS):
                    if not cs:
                        break
                    taxa = '' if i == 0 else (t(' • {p}% da etapa anterior', p=f'{chegaram[i] / chegaram[i - 1] * 100:.0f}') if chegaram[i - 1] else ' • —')
                    with ui.row().classes('w-full items-center no-wrap gap-2 mt-2'):
                        ui.label(t(nome)).classes('text-[13px] w-36 shrink-0')
                        with ui.element('div').classes('flex-1'):
                            ui.element('div').classes('barra').style(
                                f"width:{chegaram[i] / max(chegaram[0], 1) * 100:.0f}%;min-width:{4 if chegaram[i] else 0}px;background:#2f6fde")
                        ui.label(f'{chegaram[i]}{taxa}').classes('text-[12px] w-48 text-right')
            # por departamento
            with ui.element('div').classes('card p-4'):
                ui.label(t('Por departamento')).classes('font-bold mb-2')
                areas = sorted({v['area'] for v in vs})
                if not areas:
                    ui.label(t('Sem vagas no período.')).classes('muted text-[13px]')
                else:
                    with ui.element('div').classes('w-full text-[13px]').style('display:grid;grid-template-columns:1.2fr repeat(4,1fr);gap:6px'):
                        for h in ('Departamento', 'Registradas', 'Concluídas', 'Canceladas', 'Tempo médio'):
                            ui.label(t(h)).classes('th')
                        for a in areas:
                            va = [v for v in vs if v['area'] == a]
                            ca = [v for v in va if concluida(v) and v.get('conclusao')]
                            for val in (a, len(va), len(ca), sum(cancelada(v) for v in va),
                                        _media([(v['conclusao'] - v['solicitacao']).days for v in ca])):
                                ui.label(str(val))
            # saídas
            with ui.element('div').classes('card p-4'):
                ui.label(t('Reprovações e desistências por coluna')).classes('font-bold mb-2')
                saidas = [c for c in cs if (c.get('status') or ST_ATIVO) != ST_ATIVO]
                if not saidas:
                    ui.label(t('Nenhuma no período.')).classes('muted text-[13px]')
                for i, (nome, _) in enumerate(COLUNAS):
                    n_r = sum(1 for c in saidas if c['col'] == i and c.get('status') == ST_REPROVADO)
                    n_d = sum(1 for c in saidas if c['col'] == i and c.get('status') == ST_DESISTENTE)
                    if n_r or n_d:
                        ui.label(t('{nome}: {n_r} reprovado(s), {n_d} desistente(s)', nome=nome, n_r=n_r, n_d=n_d)).classes('text-[13px] mt-1')
    corpo()
@ui.page('/entrevistas/semana')
def pg_semana(inicio: str = '', minhas: int = 0):
    """3.4: visão de agenda por semana (segunda a domingo)."""
    if (r := guarda(None)) is not None:
        return r
    holder = layout('entrevistas', 'Recrutamento & Seleção | Calendário da semana')
    base = _data_ou(inicio, hoje())
    st = dict(seg=base - timedelta(days=base.weekday()), minhas=bool(minhas))
    def ir(dias):
        st['seg'] = st['seg'] + timedelta(days=dias) if dias else hoje() - timedelta(days=hoje().weekday())
        corpo.refresh()
    with titulo_secao(t('Calendário da semana'), t('Entrevistas de segunda a domingo.')):
        ui.button(t('Lista de entrevistas'), icon='list', on_click=lambda: ui.navigate.to('/entrevistas')).props('flat no-caps color=indigo-7')
    with ui.row().classes('w-full items-center gap-2 mt-2'):
        ui.button(icon='chevron_left', on_click=lambda: ir(-7)).props('flat round color=indigo-7')
        ui.button(t('Esta semana'), on_click=lambda: ir(0)).props('outline dense no-caps color=indigo-7')
        ui.button(icon='chevron_right', on_click=lambda: ir(7)).props('flat round color=indigo-7')
        sw = ui.switch(t('Só as minhas'), value=st['minhas'])
        sw.on_value_change(lambda ev: (st.update(minhas=ev.value), corpo.refresh()))
    @ui.refreshable
    def corpo():
        seg, u = st['seg'], sessao()
        dom = seg + timedelta(days=6)
        ui.label(f"{seg:%d/%m} a {dom:%d/%m/%Y}").classes('font-bold mt-2')
        ents = [e for e in ES() if seg <= e['data'] <= dom
                and (not st['minhas'] or (u and u['id'] in (e.get('entrevistadores') or [])))]
        with ui.element('div').classes('w-full grid gap-2 mt-2').style('grid-template-columns:repeat(auto-fit,minmax(150px,1fr))'):
            for i in range(7):
                dia = seg + timedelta(days=i)
                do_dia = sorted((e for e in ents if e['data'] == dia), key=lambda e: hhmm(e['inicio']))
                destaque = 'border:2px solid #1e3a8a' if dia == hoje() else ''
                with ui.element('div').classes('card p-2 flex flex-col gap-2').style(f'min-height:160px;{destaque}'):
                    ui.label(f"{t(DIAS[i])} {dia:%d/%m}").classes('font-bold text-[13px]' + (' text-[#1e3a8a]' if dia == hoje() else ''))
                    if not do_dia:
                        ui.label('—').classes('muted text-xs')
                    for e in do_dia:
                        c = cand(e['cand_id'])
                        v = vaga(c['vaga_id']) if c else None
                        pres = (e.get('modalidade') or 'teams') == 'presencial'
                        with ui.element('div').classes('rounded p-2 text-[12px] cursor-pointer').style(
                                f"background:{'#fdf0dc' if pres else '#e3edfd'}").on(
                                'click', lambda c=c: ui.navigate.to(f"/ats?vaga_id={c['vaga_id']}") if c else None):
                            ui.label(f"{hhmm(e['inicio'])}–{hhmm(e['fim'])}").classes('font-bold')
                            ui.label(c['nome'] if c else '—')
                            ui.label(f"{t(e['tipo'])} • {v['titulo'] if v else '—'}").classes('muted text-[11px]')
                            ui.label(('📍 ' + (e.get('local') or t('Presencial')) if pres else t('💻 Teams'))).classes('text-[11px]')
                            if e.get('entrevistadores'):
                                ui.label(', '.join(nomes_entrevistadores(e))).classes('muted text-[11px]')
        if not ents:
            ui.label(t('Nenhuma entrevista nesta semana.')).classes('muted text-sm mt-2')
    corpo()
@ui.page('/historico')
def pg_historico(vaga_id: int | None = None):
    """3.10: histórico completo (direto do MySQL) com filtro por período, usuário, vaga e texto."""
    if (r := guarda('historico')) is not None:
        return r
    holder = layout('relatorios', 'Recrutamento & Seleção | Histórico completo')
    vis = {v['id']: f"{codigo(v)} • {v['titulo']}" for v in sorted(VG(), key=lambda v: -v['id'])}
    st = dict(de=hoje() - timedelta(days=30), ate=hoje(), vaga=vaga_id if vaga_id in vis else None, autor=None, termo='', itens=[])
    with titulo_secao(t('Histórico completo'), t('Todas as alterações gravadas, com filtros.')):
        ui.button(t('Exportar (CSV)'), icon='download', on_click=lambda: exportar()).props('outline no-caps color=indigo-7')
        ui.button(t('Voltar'), icon='arrow_back', on_click=lambda: ui.navigate.to('/relatorios')).props('flat no-caps color=indigo-7')
    with ui.row().classes('w-full items-center gap-2 mt-2'):
        i_de = ui.input(t('De'), value=st['de'].isoformat()).props('outlined dense type=date').classes('w-40')
        i_ate = ui.input(t('Até'), value=st['ate'].isoformat()).props('outlined dense type=date').classes('w-40')
        s_vaga = ui.select({None: t('Todas as vagas'), **vis}, value=st['vaga'], label=t('Vaga'), with_input=True).props('outlined dense').classes('w-72')
        s_aut = ui.select({None: t('Todos'), **{x['nome']: x['nome'] for x in sorted(USUARIOS, key=lambda x: x['nome'])}},
                          value=None, label=t('Feito por')).props('outlined dense').classes('w-52')
        i_txt = ui.input(t('Contém o texto')).props('outlined dense clearable').classes('w-52')
        ui.button(t('Buscar'), icon='search', on_click=lambda: buscar()).props('unelevated no-caps color=indigo-9')
    def buscar():
        de, ate = _data_ou(i_de.value, st['de']), _data_ou(i_ate.value, st['ate'])
        if de > ate:
            de, ate = ate, de
        if s_vaga.value:
            ids = {s_vaga.value}
        else:
            ids = set(vis) | ({0} if pode('admin.cadastros') else set())
            if sessao() and sessao()['perfil'] == 'DEV':
                ids = None
        try:
            st['itens'] = db.consultar_historico(de, ate, ids, (i_txt.value or '').strip(), s_aut.value or '')
        except Exception as erro:  # noqa: BLE001
            _avisar(t('Erro ao consultar o MySQL: {mensagem_erro}', mensagem_erro=db.mensagem_erro(erro)))
            return
        st['de'], st['ate'] = de, ate
        lista.refresh()
    def exportar():
        if not st['itens']:
            ui.notify(t('Faça uma busca antes de exportar.'), type='warning')
            return
        _baixar_csv([['Quando', 'Vaga', 'Alteração']] + [[h['quando'].strftime('%d/%m/%Y %H:%M'), vis.get(h['vaga_id'], ''), h['txt']]
                                                          for h in st['itens']], f"historico_{st['de']:%Y%m%d}_{st['ate']:%Y%m%d}.csv")
    @ui.refreshable
    def lista():
        itens = st['itens']
        ui.label(t('{n_itens} registro(s)', n_itens=len(itens)) + (t(' — mostrando os 5.000 mais recentes') if len(itens) >= 5000 else '')).classes('muted text-xs mt-2')
        with ui.element('div').classes('card p-3 w-full mt-1'):
            if not itens:
                vazio(t('Nenhuma alteração encontrada com esses filtros.'))
            for h in itens[:1000]:
                with ui.row().classes('w-full no-wrap items-start gap-2 py-1 border-b border-[#eef0f5]'):
                    ui.label(h['quando'].strftime('%d/%m/%Y %H:%M')).classes('muted text-[12px] w-32 shrink-0')
                    ui.label(vis.get(h['vaga_id'], '—' if h['vaga_id'] is None else t('Vaga não visível'))).classes('text-[12px] w-56 shrink-0 truncate')
                    ui.label(h['txt']).classes('text-[13px]')
            if len(itens) > 1000:
                ui.label(t('Exibindo 1.000 na tela; o CSV traz todos os registros encontrados.')).classes('muted text-xs mt-2')
    buscar()
 