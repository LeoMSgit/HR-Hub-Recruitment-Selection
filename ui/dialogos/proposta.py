"""Convites, proposta, posições e observações da vaga (v0.19).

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
# v0.19 — convites, proposta, posições e observações da vaga
# ---------------------------------------------------------------------
def emails_convite(c, entrevistadores):
    """E-mails dos entrevistadores + do candidato (sem repetir)."""
    emails = [usuario(uid)['email'] for uid in (entrevistadores or []) if usuario(uid) and usuario(uid).get('email')]
    if c and c.get('email'):
        emails.append(c['email'])
    vistos = set()
    return [x for x in emails if not (x.lower() in vistos or vistos.add(x.lower()))]
def link_convite_presencial(assunto, data, ini, fim, emails, endereco, texto=''):
    """Abre 'Novo evento' no Outlook na Web com local físico (sem sala online)."""
    from urllib.parse import quote, urlencode
    q = {'subject': assunto, 'startdt': f'{data.isoformat()}T{hhmm(ini)}:00-03:00',
         'enddt': f'{data.isoformat()}T{hhmm(fim)}:00-03:00', 'location': endereco, 'path': '/calendar/action/compose'}
    if emails:
        q['to'] = ','.join(emails)
    if texto:
        q['body'] = texto
    return 'https://outlook.office.com/calendar/deeplink/compose?' + urlencode(q, quote_via=quote)
def proposta(c):
    return PROPOSTAS.get(c['id']) if c and c.get('id') else None
def proposta_aceita(c):
    p = proposta(c)
    return bool(p and p['status'] == 'aceita')
def preenchidas(v):
    return sum(1 for c in ativos_da_vaga(v['id']) if c['col'] == COL_CONTRATADO) if v else 0
def moeda(x):
    return ('R$ ' + f'{x:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')) if x is not None else ''
def faixa(v):
    a, b = v.get('salario_min'), v.get('salario_max')
    if a is None and b is None:
        return t('A definir')
    if a is not None and b is not None:
        return t('{a} a {b}', a=moeda(a), b=moeda(b))
    return t('a partir de {v}', v=moeda(a)) if a is not None else t('até {v}', v=moeda(b))
def fechar_se_completa(v):
    """2.8: conclui a vaga quando todas as posições foram preenchidas e o controle de aprovações está completo."""
    if not v or v['etapa'] != E_PROPOSTA or preenchidas(v) < int(v['posicoes'] or 1):
        return
    ok, motivo, _ = pode_avancar(v)
    if not ok:
        _avisar(t('Todas as posições preenchidas, mas a vaga ainda não pode ser concluída: {motivo}', motivo=motivo), 'warning')
        return
    if mudar_etapa(v, E_CONCLUIDA, 'todas as posições preenchidas'):
        _avisar(t('{titulo}: todas as posições preenchidas — vaga concluída.', titulo=v['titulo']), 'positive')
def dlg_proposta(holder, c, depois):
    """2.7: salário, início e situação da proposta. Só com proposta aceita o candidato vai para Contratado."""
    v = vaga(c['vaga_id'])
    if negar('cand.gerenciar', v):
        return
    p = dict(proposta(c) or {})
    d, card = novo_dialogo(holder, t('Proposta — {nome}', nome=c['nome']), 520)
    with card:
        if v:
            ui.label(t('{titulo} • faixa da vaga: {faixa}', titulo=v['titulo'], faixa=faixa(v))).classes('muted text-xs')
        with ui.row().classes('w-full no-wrap'):
            sal = ui.number(t('Salário proposto (R$)'), value=p.get('salario'), min=0, format='%.2f',
                            validation=lambda x: 'Informe o salário (obrigatório para proposta aceita)' if (stt.value == 'aceita' and x in (None, '')) else None).classes('flex-1').props('outlined')
            ini = ui.input(t('Data de início'), value=p['inicio'].isoformat() if p.get('inicio') else '',
                           validation=lambda x: 'Informe a data de início (obrigatória para proposta aceita)' if (stt.value == 'aceita' and not x) else None).classes('flex-1').props(
                'outlined type=date')
        stt = ui.select({k: t(x) for k, x in STATUS_PROP.items()}, value=p.get('status') or 'enviada', label=t('Situação')).classes('w-full').props('outlined')
        stt.on_value_change(lambda _: (sal.validate(), ini.validate()))
        obs = ui.textarea(t('Observação'), value=p.get('obs', '')).classes('w-full').props('outlined autogrow maxlength=500')
        if p.get('quando'):
            ui.label(t('Última atualização: {strftime}', strftime=p['quando'].strftime('%d/%m/%Y %H:%M')) + (t(' por {autor}', autor=p['autor']) if p.get('autor') else '')
                     ).classes('muted text-xs')
    def salvar():
        try:
            inicio = date.fromisoformat(ini.value) if ini.value else None
        except ValueError:
            ui.notify(t('Informe uma data de início válida.'), type='warning')
            return
        if not validar_campos(sal, ini):
            aviso_campos()
            return
        if stt.value != 'aceita' and c['col'] == COL_CONTRATADO:
            ui.notify(t('O candidato já está em Contratado. Volte-o para Proposta antes de mudar a situação.'), type='warning')
            return
        u = sessao()
        novo = dict(cand_id=c['id'], salario=float(sal.value) if sal.value not in (None, '') else None, inicio=inicio,
                    status=stt.value, obs=(obs.value or '').strip(), autor=u['nome'] if u else '',
                    quando=datetime.now().replace(microsecond=0))
        try:
            db.salvar_proposta(novo)
        except Exception as erro:  # noqa: BLE001
            _avisar(t('Erro ao salvar no MySQL — a proposta NÃO foi gravada: {mensagem_erro}', mensagem_erro=db.mensagem_erro(erro)))
            return
        ant = (p.get('status') if p else None)
        PROPOSTAS[c['id']] = novo
        log(f"{c['nome']}: proposta {STATUS_PROP[novo['status']].lower()}"
            + (f" ({moeda(novo['salario'])}, início {fmt(inicio)})" if novo['salario'] is not None else '')
            + (' — atualizada' if ant else ''), c['vaga_id'])
        d.close()
        ui.notify(t('Proposta salva.'), type='positive')
        depois()
    botoes(d, card, t('Salvar'), salvar)
    d.open()
def obs_da_vaga(v):
    return [o for o in OBS_VAGA if v and o['vaga_id'] == v['id']]
def dlg_obs_vaga(holder, v, depois):
    """2.13: observações da equipe na vaga."""
    d, card = novo_dialogo(holder, t('Observações — {titulo}', titulo=v['titulo']), 560)
    u = sessao()
    with card:
        lista = ui.column().classes('w-full gap-2').style('max-height:340px;overflow-y:auto')
        def desenhar():
            lista.clear()
            with lista:
                obs = obs_da_vaga(v)
                if not obs:
                    ui.label(t('Nenhuma observação registrada.')).classes('muted text-sm')
                for o in obs:
                    with ui.column().classes('w-full gap-0 p-2 rounded').style('background:#f4f6fb'):
                        with ui.row().classes('w-full items-center no-wrap'):
                            ui.label(f"{o['autor'] or '—'} • {o['quando'].strftime('%d/%m/%Y %H:%M')}").classes('muted text-xs')
                            ui.space()
                            if u and (o['autor'] == u['nome'] or pode('admin.cadastros')):
                                ui.button(icon='delete', on_click=lambda o=o: excluir(o)).props('flat dense round size=sm color=grey-7')
                        ui.label(o['texto']).classes('text-[13px]').style('white-space:pre-line')
        txt = ui.textarea(t('Nova observação')).classes('w-full').props('outlined autogrow maxlength=2000')
        def excluir(o):
            try:
                db.excluir_obs_vaga(o['id'])
            except Exception as erro:  # noqa: BLE001
                _avisar(t('Erro ao excluir no MySQL: {mensagem_erro}', mensagem_erro=db.mensagem_erro(erro)))
                return
            OBS_VAGA.remove(o)
            desenhar()
        def adicionar():
            tx = (txt.value or '').strip()
            if len(tx) < 2:
                ui.notify(t('Escreva a observação.'), type='warning')
                return
            o = dict(id=None, vaga_id=v['id'], autor=u['nome'] if u else '', texto=tx,
                     quando=datetime.now().replace(microsecond=0))
            try:
                db.inserir_obs_vaga(o)
            except Exception as erro:  # noqa: BLE001
                _avisar(t('Erro ao salvar no MySQL — a observação NÃO foi gravada: {mensagem_erro}', mensagem_erro=db.mensagem_erro(erro)))
                return
            OBS_VAGA.insert(0, o)
            txt.set_value('')
            desenhar()
        desenhar()
        with ui.row().classes('w-full justify-end gap-2'):
            ui.button(t('Adicionar'), icon='add', on_click=adicionar).props('unelevated no-caps color=indigo-9')
            ui.button(t('Fechar'), on_click=lambda: (d.close(), depois(v['id']))).props('flat no-caps')
    d.open()
 