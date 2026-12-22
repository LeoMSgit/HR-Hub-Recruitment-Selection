"""Carga inicial do MySQL e laço da integração de agenda.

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
def iniciar_dados():
    try:
        db.carregar_departamentos(DEPTOS)
        db.carregar_parametros(PARAM)
        atualizar_areas()
        db.carregar(VAGAS, CANDIDATOS, ENTREVISTAS, HISTORICO)
        db.carregar_pessoas(PESSOAS, OBS)
        db.carregar_anexos(ANEXOS)
        db.carregar_pareceres(PARECERES)
        db.carregar_propostas(PROPOSTAS)
        db.carregar_obs_vaga(OBS_VAGA)
        db.carregar_acesso(PERFIS_DB, PERMISSOES_DB, MATRIZ)
        db.carregar_cadastros(USUARIOS, CARGOS)
        atualizar_responsaveis()
    except Exception as erro:  # noqa: BLE001
        sys.exit(f'Não foi possível ler o MySQL: {erro}\n'
                 'Confira o usuário/senha do MySQL e se as migrações foram aplicadas (alembic upgrade head).')
    if '--exemplo' in sys.argv:
        if VAGAS:
            sys.exit('O banco já tem vagas; os dados de exemplo não foram carregados.')
        vagas, cands, ents = dados_exemplo()
        pessoas = []
        for c in cands:  # uma pessoa por e-mail
            p = next((x for x in pessoas if x['email'] == c['email']), None)
            if not p:
                p = dict(id=len(pessoas) + 1, nome=c['nome'], email=c['email'], telefone='', linkedin='',
                         tags=list(c['tags']), resumo='', criado_em=c['data'], versao=1)
                pessoas.append(p)
            c['pessoa_id'] = p['id']
        db.carga_inicial(vagas, cands, ents, pessoas)
        PESSOAS.extend(pessoas)
        VAGAS.extend(vagas)
        CANDIDATOS.extend(cands)
        ENTREVISTAS.extend(ents)
        print(f'Dados de exemplo gravados: {len(VAGAS)} vagas, {len(CANDIDATOS)} candidatos, {len(ENTREVISTAS)} entrevistas.')
    for v in VAGAS:  # vagas que chegaram à proposta antes da v0.12 ganham o controle de aprovações
        if v['etapa'] == E_PROPOSTA and not v['aprovacoes']:
            montar_aprovacoes(v)
            gravar('vaga', v)
    try:
        feitos = processar_exclusao_arquivos()  # conclui exclusões físicas que ficaram pendentes (v0.24)
        if feitos:
            print(f'Arquivos pendentes de exclusão apagados: {feitos}.')
    except Exception as erro:  # noqa: BLE001
        print('Fila de exclusão de arquivos:', type(erro).__name__)
    print(f'MySQL: {len(DEPTOS)} departamentos, {len(VAGAS)} vagas, {len(CANDIDATOS)} candidatos, '
          f'{len(ENTREVISTAS)} entrevistas carregados.')
async def _laco_integracao():
    while True:
        await asyncio.sleep(60)
        try:
            if integracao_ativa():
                await processar_fila_async()
        except Exception as erro:  # noqa: BLE001
            print('Integração de agenda:', erro)
app.on_startup(lambda: background_tasks.create(_laco_integracao(), name='integracao_agenda'))
async def _laco_arquivos():
    """A cada 10 minutos tenta apagar do disco os arquivos que já saíram do banco (LGPD)."""
    while True:
        await asyncio.sleep(600)
        try:
            await run.io_bound(processar_exclusao_arquivos)
        except Exception as erro:  # noqa: BLE001
            print('Fila de exclusão de arquivos:', type(erro).__name__)
app.on_startup(lambda: background_tasks.create(_laco_arquivos(), name='exclusao_arquivos'))
