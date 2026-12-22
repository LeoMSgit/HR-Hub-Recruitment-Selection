"""Prazos, alertas, sino e Minha área (v0.20).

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
# v0.20 — prazos, alertas, avisos e Minha área
# ---------------------------------------------------------------------
def limite(chave, padrao):
    try:
        return max(1, int(PARAM.get(chave) or padrao))
    except (TypeError, ValueError):
        return padrao
def dias_na_etapa(v):
    base = v.get('data_etapa') or v.get('inicio') or v.get('solicitacao')
    return (hoje() - base).days if base else 0
def dias_cand(c):
    return (hoje() - c['data']).days if c.get('data') else 0
def vaga_parada(v):
    return ativa(v) and em_andamento(v) and dias_na_etapa(v) > limite('alerta_dias_vaga', 10)
def cand_parado(c):
    v = vaga(c['vaga_id'])
    return bool(v and ativa(v) and em_andamento(v) and cand_ativo(c) and c['col'] < COL_CONTRATADO
                and dias_cand(c) > limite('alerta_dias_cand', 7))
def proposta_parada(c):
    p = proposta(c)
    return bool(p and p['status'] == 'enviada' and cand_ativo(c) and p.get('quando')
                and (datetime.now() - p['quando']).days > limite('alerta_dias_proposta', 5))
def minha_vaga(v, u):
    """Vagas que dizem respeito ao usuário: conduz, solicitou ou (perfil de departamento) são do seu departamento."""
    if not u or not v:
        return False
    if u['perfil'] == 'DEV':
        return True
    return (e_responsavel(v, u) or v.get('solicitante_id') == u['id']
            or (escopo_depto(u) and v['area'] == u['departamento']))
def minhas_entrevistas(u, futuras=True):
    base = entrevistas_futuras() if futuras else ES()
    return [e for e in base if u and u['id'] in (e.get('entrevistadores') or [])]
def meus_pareceres_pendentes(u):
    return sorted((e for e in ES() if u and u['id'] in (e.get('entrevistadores') or []) and ja_ocorreu(e)
                   and not any(p['usuario_id'] == u['id'] for p in pareceres_de(e))
                   and cand(e['cand_id']) and cand_ativo(cand(e['cand_id']))), key=lambda e: (e['data'], e['inicio']))
def alertas_usuario(u):
    """Pendências calculadas (não ficam gravadas): o que depende do usuário agora."""
    if not u:
        return []
    al = []
    conduz = [v for v in VG() if em_andamento(v) and (e_responsavel(v, u) or u['perfil'] == 'DEV')]
    minhas = [v for v in VG() if em_andamento(v) and minha_vaga(v, u)]
    for v in minhas:
        if vaga_parada(v):
            al.append(dict(icone='hourglass_bottom', cor='#b42318', rota=f"/?vaga_sel={v['id']}",
                           txt=t('{titulo}: {dias_na_etapa} dias em “{v}”', titulo=v['titulo'], dias_na_etapa=dias_na_etapa(v), v=t(ETAPAS[v['etapa'] - 1]))))
    if pode('vaga.responsavel'):
        for v in VG():
            if em_andamento(v) and ativa(v) and not v['responsavel']:
                al.append(dict(icone='person_add', cor='#c26c00', rota=f"/?vaga_sel={v['id']}",
                               txt=t('{titulo}: solicitação sem Responsável RH', titulo=v['titulo'])))
    for v in conduz:
        if v['etapa'] == E_PROPOSTA and ativa(v) and aprov_pendentes(v):
            al.append(dict(icone='fact_check', cor='#c26c00', rota='/aprovacoes',
                           txt=t('{titulo}: {aprov_pendentes} aprovação(ões) a registrar', titulo=v['titulo'], aprov_pendentes=aprov_pendentes(v))))
        for c in ativos_da_vaga(v['id']):
            if cand_parado(c):
                al.append(dict(icone='person_off', cor='#c26c00', rota=f"/ats?vaga_id={v['id']}",
                               txt=t('{nome}: {dias_cand} dias em “{v}” ({titulo})', nome=c['nome'], dias_cand=dias_cand(c), v=t(COLUNAS[c['col']][0]), titulo=v['titulo'])))
            if proposta_parada(c):
                al.append(dict(icone='mark_email_unread', cor='#c26c00', rota=f"/ats?vaga_id={v['id']}",
                               txt=t('{nome}: proposta enviada há {days} dias sem resposta', nome=c['nome'], days=(datetime.now() - proposta(c)['quando']).days)))
    for e in minhas_entrevistas(u):
        if e['data'] == hoje():
            c = cand(e['cand_id'])
            al.append(dict(icone='event', cor='#2f6fde', rota='/entrevistas?filtro=minhas',
                           txt=t('Hoje {hhmm}: entrevista com {v}', hhmm=hhmm(e['inicio']), v=(c['nome'] if c else t('candidato')))))
    for e in meus_pareceres_pendentes(u):
        c = cand(e['cand_id'])
        al.append(dict(icone='rate_review', cor='#2f6fde', rota='/entrevistas?filtro=parecer',
                       txt=t('Parecer pendente: {v} ({fmt})', v=(c['nome'] if c else t('candidato')), fmt=fmt(e['data']))))
    return al
def novidades_usuario(u, limite_itens=15):
    """O que mudou nas vagas do usuário desde a última vez que ele abriu o sino (feito por outras pessoas)."""
    if not u:
        return []
    try:
        visto = datetime.fromisoformat(app.storage.user.get('avisos_visto') or '2000-01-01T00:00:00')
    except (TypeError, ValueError):
        visto = datetime(2000, 1, 1)
    ids = {v['id'] for v in VG() if minha_vaga(v, u)}
    meu = f" — por {u['nome']}"
    return [h for h in HISTORICO if h['quando'] > visto and h.get('vaga_id') in ids and not h['txt'].endswith(meu)][:limite_itens]
def sino(u):
    al, nov = alertas_usuario(u), novidades_usuario(u)
    total = len(al) + len(nov)
    def marcar_lidas():
        app.storage.user['avisos_visto'] = datetime.now().replace(microsecond=0).isoformat()
        ui.notify(t('Novidades marcadas como lidas.'), type='info')
    with ui.button(icon='notifications').props('flat round color=grey-8'):
        if total:
            ui.badge(str(total if total < 100 else '99+'), color='red').props('floating')
        with ui.menu().classes('p-0').style('width:380px;max-width:95vw'):
            with ui.column().classes('w-full gap-0'):
                ui.label(t('Pendências')).classes('font-bold text-sm px-3 pt-3 pb-1')
                if not al:
                    ui.label(t('Nada pendente para você.')).classes('muted text-xs px-3 pb-2')
                for a in al[:20]:
                    with ui.row().classes('w-full items-center no-wrap gap-2 px-3 py-1 cursor-pointer hover:bg-[#f4f6fb]').on(
                            'click', lambda r=a['rota']: ui.navigate.to(r)):
                        ui.icon(a['icone']).style(f"color:{a['cor']}").classes('text-lg')
                        ui.label(a['txt']).classes('text-[12px]')
                if len(al) > 20:
                    ui.link(t('Ver todas ({n})', n=len(al)), '/inicio').classes('text-xs px-3')
                ui.separator().classes('my-1')
                with ui.row().classes('w-full items-center px-3'):
                    ui.label(t('Novidades nas suas vagas')).classes('font-bold text-sm')
                    ui.space()
                    if nov:
                        ui.button(t('Marcar como lidas'), on_click=marcar_lidas).props('flat dense no-caps size=sm color=indigo-7')
                if not nov:
                    ui.label(t('Nenhuma novidade desde a última leitura.')).classes('muted text-xs px-3 pb-3')
                for h in nov:
                    with ui.row().classes('w-full items-start no-wrap gap-2 px-3 py-1 cursor-pointer hover:bg-[#f4f6fb]').on(
                            'click', lambda h=h: ui.navigate.to(f"/?vaga_sel={h['vaga_id']}")):
                        ui.label(h['quando'].strftime('%d/%m %H:%M')).classes('muted text-[11px] w-16 shrink-0')
                        ui.label(h['txt']).classes('text-[12px]')
                ui.element('div').classes('pb-2')
def dlg_prazos(holder, depois):
    if negar('admin.cadastros'):
        return
    d, card = novo_dialogo(holder, t('Prazos dos alertas'), 460)
    with card:
        ui.label(t('Um alerta aparece quando o item passa do número de dias abaixo.')).classes('muted text-xs')
        nv = ui.number(t('Vaga parada na mesma etapa (dias)'), value=limite('alerta_dias_vaga', 10), min=1, max=365, format='%d').classes('w-full').props('outlined')
        nc = ui.number(t('Candidato parado na mesma coluna (dias)'), value=limite('alerta_dias_cand', 7), min=1, max=365, format='%d').classes('w-full').props('outlined')
        np_ = ui.number(t('Proposta enviada sem resposta (dias)'), value=limite('alerta_dias_proposta', 5), min=1, max=365, format='%d').classes('w-full').props('outlined')
    def salvar():
        valores = {'alerta_dias_vaga': str(int(nv.value or 10)), 'alerta_dias_cand': str(int(nc.value or 7)),
                   'alerta_dias_proposta': str(int(np_.value or 5))}
        try:
            db.salvar_parametros(valores)
        except Exception as erro:  # noqa: BLE001
            _avisar(t('Erro ao salvar no MySQL: {mensagem_erro}', mensagem_erro=db.mensagem_erro(erro)))
            return
        PARAM.update(valores)
        log('Prazos dos alertas alterados: ' + ', '.join(f'{k.split("_")[-1]} {v} dias' for k, v in valores.items()))
        d.close()
        ui.notify(t('Prazos atualizados.'), type='positive')
        depois()
    botoes(d, card, t('Salvar'), salvar)
    d.open()
@ui.page('/inicio')
def pg_inicio():
    """2.11: tela inicial por perfil — mostra só as seções que fazem sentido para quem está logado."""
    if (r := guarda(None)) is not None:
        return r
    holder = layout('inicio', f"Recrutamento & Seleção | Minha área")
    u = sessao()
    def atualizar(_=None):
        corpo.refresh()
    def linha(icone, cor, txt, sub, rota):
        with ui.row().classes('w-full items-center no-wrap gap-3 py-2 px-2 rounded cursor-pointer hover:bg-[#f4f6fb]').on(
                'click', lambda r=rota: ui.navigate.to(r)):
            ui.icon(icone).style(f'color:{cor}').classes('text-xl')
            with ui.column().classes('gap-0 min-w-0'):
                ui.label(txt).classes('text-[13px] font-semibold')
                if sub:
                    ui.label(sub).classes('muted text-[12px]')
    def secao(titulo, itens, vazio_txt, render, mais=None):
        with ui.element('div').classes('card p-4 w-full'):
            with ui.row().classes('w-full items-center'):
                ui.label(f'{t(titulo)} ({len(itens)})').classes('font-bold')
                ui.space()
                if mais:
                    ui.link(t('Ver tudo →'), mais).classes('link text-xs')
            if not itens:
                ui.label(t(vazio_txt)).classes('muted text-sm mt-1')
            for x in itens[:8]:
                render(x)
    @ui.refreshable
    def corpo():
        conduz = [v for v in VG() if em_andamento(v) and e_responsavel(v, u)]
        solic = [v for v in VG() if em_andamento(v) and (v.get('solicitante_id') == u['id']
                                                         or (escopo_depto(u) and v['area'] == u['departamento']))]
        ents = minhas_entrevistas(u)
        pend_par = meus_pareceres_pendentes(u)
        aprov = [v for v in VG() if v['etapa'] == E_PROPOSTA and ativa(v) and aprov_pendentes(v) and minha_vaga(v, u)]
        al = alertas_usuario(u)
        botao = ('Prazos dos alertas', lambda: dlg_prazos(holder, atualizar)) if pode('admin.cadastros') else None
        with titulo_secao(t('Olá, {v}', v=u['nome'].split()[0]), t('O que depende de você e o andamento das suas vagas.')):
            if botao:
                ui.button(t(botao[0]), icon='tune', on_click=botao[1]).props('outline no-caps color=indigo-7')
        with grade(None, 190).classes('mt-2'):
            kpi('notifications_active', '#b42318', '#fff', t('Pendências'), len(al), t('Ver abaixo'), lambda: None)
            if conduz or pode('vaga.responsavel'):
                kpi('work_outline', COR_RECR, '#fff', t('Vagas que conduzo'), len(conduz), t('Vagas em andamento'), '/ats')
            if solic:
                kpi('assignment', COR_SOLIC, '#fff', (t('Minhas solicitações') if not escopo_depto(u) else t('Vagas do departamento')),
                    len(solic), t('Ver solicitações'), '/solicitacoes')
            kpi('event', COR_RECR, '#fff', t('Minhas próximas entrevistas'), len(ents), t('Ver entrevistas'), '/entrevistas?filtro=minhas')
            if aprov:
                kpi('fact_check', COR_APROV, '#fff', t('Aprovações em acompanhamento'), len(aprov), t('Ver aprovações'), '/aprovacoes')
        with ui.element('div').classes('w-full grid gap-3 mt-3').style('grid-template-columns:repeat(auto-fit,minmax(420px,1fr))'):
            secao('Pendências', al, 'Nada pendente para você. 🎉',
                  lambda a: linha(a['icone'], a['cor'], a['txt'], '', a['rota']))
            if conduz or pode('vaga.responsavel'):
                secao('Vagas que conduzo', sorted(conduz, key=lambda v: -dias_na_etapa(v)), 'Nenhuma vaga sob sua responsabilidade.',
                      lambda v: linha('work_outline', '#b42318' if vaga_parada(v) else COR_RECR, f"{v['titulo']} • {v['area']}",
                                      t('{etapa} há {dias} dia(s) • próxima ação: {acao}', etapa=t(ETAPAS[v['etapa'] - 1]), dias=dias_na_etapa(v), acao=t(acao(v)))
                                      + (t(' • {n}/{total} posição(ões)', n=preenchidas(v), total=v['posicoes']) if v['etapa'] >= E_SELECAO else ''),
                                      f"/?vaga_sel={v['id']}"), '/ats')
            if solic:
                secao('Minhas solicitações' if not escopo_depto(u) else 'Vagas do departamento', solic, '',
                      lambda v: linha('assignment', COR_SOLIC, f"{codigo(v)} • {v['titulo']}",
                                      t('{etapa} • {situacao} • Responsável RH: {resp}', etapa=t(ETAPAS[v['etapa'] - 1]), situacao=t(SITUACOES[sit(v)]), resp=v['responsavel'] or t('a definir')),
                                      f"/?vaga_sel={v['id']}"), '/solicitacoes')
            def r_ent(e):
                c = cand(e['cand_id'])
                v = vaga(c['vaga_id']) if c else None
                linha('event', COR_RECR, f"{fmt(e['data'])} {hhmm(e['inicio'])} • {c['nome'] if c else '—'}",
                      f"{t(e['tipo'])} • {v['titulo'] if v else '—'} • {t(MODALIDADES.get(e.get('modalidade') or 'teams', ''))}",
                      '/entrevistas?filtro=minhas')
            secao('Minhas próximas entrevistas', ents, 'Nenhuma entrevista em que você seja entrevistador.', r_ent,
                  '/entrevistas?filtro=minhas')
            if pend_par:
                secao('Pareceres que faltam', pend_par, '', lambda e: linha(
                    'rate_review', COR_RECR, f"{(cand(e['cand_id']) or {}).get('nome', '—')} • {fmt(e['data'])}", t(e['tipo']),
                    '/entrevistas?filtro=parecer'), '/entrevistas?filtro=parecer')
            if aprov:
                secao('Aprovações em acompanhamento', aprov, '', lambda v: linha(
                    'fact_check', COR_APROV, v['titulo'],
                    t('Pendente: ') + ', '.join(a['papel'] for a in v['aprovacoes'] if not a['ok']), '/aprovacoes'), '/aprovacoes')
    corpo()
 