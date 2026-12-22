"""Etapas, colunas do quadro, cores, menu e listas fixas.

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
# Constantes do processo (a requisição chega aprovada pelo Approvals)
# =====================================================================
ETAPAS = ['Solicitação recebida', 'Validação RH', 'Alinhamento e abertura',
          'Seleção e entrevistas', 'Proposta e aprovações', 'Contratação']
E_RECEBIDA, E_VALIDACAO, E_ABERTURA, E_SELECAO, E_PROPOSTA, E_CONCLUIDA = 1, 2, 3, 4, 5, 6
N_ETAPAS = len(ETAPAS)
RECRUTAMENTO = (E_ABERTURA, E_SELECAO, E_PROPOSTA)  # etapas exibidas no painel de recrutamento
COR_SOLIC, COR_RECR, COR_APROV, COR_CONC = '#7c3aed', '#2f6fde', '#c26c00', '#1f9d55'
COR_ETAPA = [('#ece6fe', COR_SOLIC), ('#ece6fe', COR_SOLIC), ('#e3edfd', COR_RECR),
             ('#e3edfd', COR_RECR), ('#fdf0dc', COR_APROV), ('#e3f6ea', COR_CONC)]
NUM_COR = COR_ETAPA
# Situação da vaga (independente da etapa) e status do candidato (independente da coluna)
SIT_ATIVA, SIT_ESPERA, SIT_CANCELADA = 'ativa', 'em_espera', 'cancelada'
SITUACOES = {SIT_ATIVA: 'Ativa', SIT_ESPERA: 'Em espera', SIT_CANCELADA: 'Cancelada'}
COR_SIT = {SIT_ESPERA: ('#fff4d6', '#9a6700', 'pause_circle'), SIT_CANCELADA: ('#fde8e8', '#b42318', 'cancel')}
ST_ATIVO, ST_REPROVADO, ST_DESISTENTE = 'ativo', 'reprovado', 'desistente'
STATUS_CAND = {ST_ATIVO: 'Ativo', ST_REPROVADO: 'Reprovado', ST_DESISTENTE: 'Desistente'}
COR_ST = {ST_REPROVADO: ('#fde8e8', '#b42318'), ST_DESISTENTE: ('#eef0f7', '#45435e')}
FILTROS_VAGA = ['Em andamento', 'Em espera', 'Canceladas', 'Concluídas', 'Todas']
ACAO = ['Analisar solicitação', 'Validar escopo', 'Publicar vaga', 'Conduzir seleção',
        'Acompanhar aprovações', 'Concluído']
CHECK = ['Requisição aprovada no Approvals', 'Descrição anexada', 'Perfil e remuneração validados',
         'Alinhamento com o gestor', 'Vaga publicada']
COLUNAS = [('Inscritos', '#e9ebf3'), ('Triagem RH', '#e1eafb'), ('Entrevista gestor', '#ebe6fb'),
           ('Proposta', '#e1f4e8'), ('Contratado', '#d8f1e1')]
COL_PROPOSTA, COL_CONTRATADO = 3, 4
CORES_AV = ['#d6538a', '#7c5cd6', '#e05a4f', '#2aa37a', '#3b82f6', '#e2a33b', '#0ea5a5', '#8b5cf6']
RESPONSAVEIS = []  # nomes dos usuários que podem conduzir vagas (filtros e relatórios)
RESP_USUARIOS = []  # os mesmos usuários (dicts), para os selects com id
USUARIOS, CARGOS = [], []
PERFIS_DB, PERMISSOES_DB, MATRIZ = [], [], {}  # carregados do MySQL (perfis, permissoes, perfil_permissoes)
DEPTOS = []  # carregados do MySQL (departamentos)
PARAM = {}  # carregados do MySQL (parametros): presidente_nome, presidente_email, depto_rh
ALCANCES = {None: '—', 'restrito': 'Restrito', 'total': 'Total'}
AREAS = []  # códigos dos departamentos ativos
MOTIVOS = ['Aumento de quadro', 'Substituição', 'Nova posição', 'Temporária']
TIPOS_ENT = ['Bate-papo com RH', 'Entrevista com gestor', 'Entrevista técnica', 'Entrevista final']
ICONES = {'FSD': 'work_outline', 'TI': 'computer', 'HR&GA': 'school', 'LGD': 'local_shipping',
          'COR': 'gavel', 'MSD': 'campaign', 'RCD': 'inventory_2', 'EPD': 'bolt', 'MRD': 'factory',
          'BDD/UID': 'insights', 'TESTE': 'science'}
DIAS = ['SEG', 'TER', 'QUA', 'QUI', 'SEX', 'SÁB', 'DOM']
MESES = ['JAN', 'FEV', 'MAR', 'ABR', 'MAI', 'JUN', 'JUL', 'AGO', 'SET', 'OUT', 'NOV', 'DEZ']
MENU = [  # (chave, ícone, rótulo, rota, seção) — na ordem do processo
    ('inicio', 'space_dashboard', 'Minha área', '/inicio', None),
    ('geral', 'home', 'Visão geral', '/', None),
    ('solicitacoes', 'assignment', 'Solicitações de vaga', '/solicitacoes', 'ABERTURA DE VAGAS'),
    ('andamento', 'work_outline', 'Vagas em andamento', '/ats', 'RECRUTAMENTO'),
    ('candidatos', 'people_outline', 'Candidatos', '/candidatos', None),
    ('entrevistas', 'event', 'Entrevistas', '/entrevistas', None),
    ('aprovacoes', 'fact_check', 'Aprovações da contratação', '/aprovacoes', None),
    ('relatorios', 'bar_chart', 'Relatórios', '/relatorios', 'ANÁLISE'),
    ('cadastros', 'manage_accounts', 'Cadastros', '/cadastros', 'ADMINISTRAÇÃO'),
    ('acessos', 'policy', 'Registro de acessos', '/acessos', None),
]
ROTULO = {m[0]: m[2] for m in MENU}
AVISO_APROV = ('Controle interno do RH: a aprovação oficial acontece no Approvals. '
               'Registre aqui somente o que já foi aprovado lá.')
