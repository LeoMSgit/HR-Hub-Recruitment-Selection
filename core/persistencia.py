"""Gravação por registro com detecção de conflito.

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
# Gravação por registro — com detecção de conflito
# =====================================================================
MSG_CONFLITO = ('Outra pessoa alterou este registro enquanto você trabalhava. '
                'Nada foi sobrescrito: os dados atuais foram recarregados. Revise e tente novamente.')
def _avisar(msg, tipo='negative'):
    print(msg)
    try:
        ui.notify(msg, type=tipo, multi_line=True)
    except Exception:  # noqa: BLE001 — fora de uma página
        pass
def _tabela(tipo):
    return {'vaga': (VAGAS, db.salvar_vaga, db.ler_vaga),
            'cand': (CANDIDATOS, db.salvar_candidato, db.ler_candidato),
            'ent': (ENTREVISTAS, db.salvar_entrevista, db.ler_entrevista)}[tipo]
def recarregar(tipo, reg):
    """Substitui o registro em memória pelo que está no MySQL (ou o remove, se foi excluído)."""
    lista, _, ler = _tabela(tipo)
    if not reg.get('id'):
        return
    try:
        atual = ler(reg['id'])
    except Exception as erro:  # noqa: BLE001
        print('Erro ao recarregar do MySQL:', erro)
        return
    if atual is None:
        if reg in lista:
            lista.remove(reg)
        if tipo == 'cand':
            ENTREVISTAS[:] = [e for e in ENTREVISTAS if e['cand_id'] != reg['id']]
    else:
        reg.clear()
        reg.update(atual)
def gravar(tipo, reg):
    """Grava UM registro ('vaga', 'cand' ou 'ent'). True = gravado. Em conflito/erro, recarrega e avisa."""
    _, salvar, _ = _tabela(tipo)
    try:
        salvar(reg)
        return True
    except db.Conflito:
        recarregar(tipo, reg)
        _avisar(MSG_CONFLITO, 'warning')
    except Exception as erro:  # noqa: BLE001
        recarregar(tipo, reg)
        _avisar(f'Erro ao salvar no MySQL — a alteração NÃO foi gravada: {db.mensagem_erro(erro)}')
    return False
def excluir(tipo, reg):
    """Exclui um candidato ('cand', com as entrevistas) ou uma entrevista ('ent'). True = excluído."""
    try:
        (db.excluir_candidato if tipo == 'cand' else db.excluir_entrevista)(reg)
        return True
    except db.Conflito:
        recarregar(tipo, reg)
        _avisar(MSG_CONFLITO, 'warning')
    except Exception as erro:  # noqa: BLE001
        _avisar(f'Erro ao excluir no MySQL — nada foi alterado: {db.mensagem_erro(erro)}')
    return False
def desatualizado(reg, lista, versao_ini):
    """Para formulários: True se o registro mudou (ou sumiu) desde que o formulário foi aberto."""
    if reg not in lista or reg.get('versao') != versao_ini:
        _avisar('Outra pessoa salvou alterações neste registro depois que você abriu o formulário. '
                'Nada foi gravado. Abra o formulário novamente para ver a versão atual.', 'warning')
        return True
    return False
