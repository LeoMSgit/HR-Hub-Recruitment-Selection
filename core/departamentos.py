"""Departamentos e aprovadores (controle da contratação).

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
# Departamentos e aprovadores (controle da contratação)
# =====================================================================
def depto(codigo):
    return next((d for d in DEPTOS if d['codigo'] == codigo), None)
def atualizar_areas():
    AREAS[:] = [d['codigo'] for d in DEPTOS if d['ativo']]
def aprovadores(v):
    """Ordem do controle de aprovações da contratação (oficial no Approvals)."""
    cod_rh = PARAM.get('depto_rh') or 'HR&GA'
    rh, dp = depto(cod_rh) or {}, depto(v['area']) or {}
    return [('RH - Responsável', v['responsavel'] or 'RH - Responsável Vaga'),
            ('RH - Diretor', rh.get('diretor') or f'Diretor {cod_rh}'),
            ('RH - MD', rh.get('md') or f'MD {cod_rh}'),
            ('Depto. requisitante - Diretor', dp.get('diretor') or f"Diretor {v['area']}"),
            ('Depto. requisitante - MD', dp.get('md') or f"MD {v['area']}"),
            ('Presidente', PARAM.get('presidente_nome') or 'Presidente')]
def montar_aprovacoes(v):
    v['aprovacoes'] = [dict(papel=p, pessoa=s, ok=False, data=None) for p, s in aprovadores(v)]
def sincronizar_pendentes(v):
    """Atualiza os nomes das aprovações ainda pendentes (ex.: diretor trocado no cadastro). True se mudou."""
    mudou = False
    for a, (papel, pessoa) in zip(v['aprovacoes'], aprovadores(v)):
        if not a['ok'] and a['papel'] == papel and a['pessoa'] != pessoa:
            a['pessoa'] = pessoa
            mudou = True
    return mudou
