"""Regras de negócio sem interface (vagas, candidatos, etapas).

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
# Regras de negócio (sem interface)
# =====================================================================
def vaga(vid):
    return next((v for v in VAGAS if v['id'] == vid), None)
def cand(cid):
    return next((c for c in CANDIDATOS if c['id'] == cid), None)
def pessoa(pid):
    return next((p for p in PESSOAS if p['id'] == pid), None)
def candidaturas_de(pid):
    return [c for c in CANDIDATOS if c.get('pessoa_id') == pid]
def pessoa_visivel(p):
    """RH (todas as vagas) vê o cadastro inteiro; perfis por departamento, só quem tem candidatura nas suas vagas."""
    u = sessao()
    if not u:
        return False
    if not escopo_depto(u):
        return True
    ids = {v['id'] for v in VG()}
    return any(c['vaga_id'] in ids for c in candidaturas_de(p['id']))
def PS():
    return [p for p in PESSOAS if pessoa_visivel(p)]
def dados_pessoa_ok(p):
    cs = candidaturas_de(p['id'])
    return any(pode('cand.dados', vaga(c['vaga_id'])) for c in cs) if cs else pode('cand.dados')
def email_pessoa(p):
    if not dados_pessoa_ok(p):
        return '•••• (oculto para o seu perfil)'
    return p['email'] or 'sem e-mail'
def pessoa_por_email(email):
    m = (email or '').strip().lower()
    return next((p for p in PESSOAS if m and (p['email'] or '').lower() == m), None)
def ultima_candidatura(p):
    cs = sorted(candidaturas_de(p['id']), key=lambda c: (c['data'] or date.min, c['id'] or 0))
    return cs[-1] if cs else None
def sincronizar_candidaturas(p):
    """Depois de salvar a pessoa: copia nome/e-mail/competências para as candidaturas em memória."""
    for c in candidaturas_de(p['id']):
        c.update(nome=p['nome'], email=p['email'], tags=list(p['tags']))
        c['versao'] = c.get('versao', 1) + 1
def recarregar_pessoa(p):
    try:
        atual = db.ler_pessoa(p['id'])
    except Exception as erro:  # noqa: BLE001
        print('Erro ao recarregar do MySQL:', erro)
        return
    if atual is None:
        if p in PESSOAS:
            PESSOAS.remove(p)
    else:
        p.clear()
        p.update(atual)
def abrir_ficha(c):
    if c.get('pessoa_id'):
        ui.navigate.to(f"/candidato/{c['pessoa_id']}")
    else:
        ui.notify('Candidato sem cadastro único. Rode a migração 0009 (alembic upgrade head).', type='warning')
def usuario(uid):
    return next((u for u in USUARIOS if u['id'] == uid), None)
def log(txt, vaga_id=None):
    """Registra no histórico (memória + MySQL). Não grava outros dados."""
    u = sessao()
    if u:
        txt = f"{txt} — por {u['nome']}"
    h = dict(quando=datetime.now().replace(microsecond=0), vaga_id=vaga_id, txt=txt[:500])
    HISTORICO.insert(0, h)
    try:
        db.inserir_historico(h)
    except Exception as erro:  # noqa: BLE001
        _avisar(f'A alteração foi gravada, mas o histórico não: {db.mensagem_erro(erro)}', 'warning')
