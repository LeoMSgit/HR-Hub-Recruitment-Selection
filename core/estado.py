"""Data atual e dados em memória (carregados do MySQL na inicialização).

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
BASE_DIR = Path(__file__).resolve().parent.parent  # pasta do projeto (onde fica o main.py)
# =====================================================================
# Data atual: calculada a cada uso — o servidor pode ficar ligado vários dias
# =====================================================================
def hoje():
    return date.today()
# Estado da aplicação — carregado do MySQL na inicialização
VAGAS, CANDIDATOS, ENTREVISTAS = [], [], []
HISTORICO = []  # dict(quando, vaga_id, txt, db_id)
PESSOAS, OBS = [], []  # v0.15: cadastro único de candidatos (pessoas) e observações da equipe
ANEXOS = []  # v0.16: currículos e anexos (metadados; arquivos na pasta anexos/)
PARECERES = []  # v0.18: pareceres de entrevista (um por entrevistador)
PROPOSTAS = {}  # v0.19: proposta por candidatura (id do candidato -> dados)
OBS_VAGA = []  # v0.19: observações da equipe nas vagas
TIPOS_CONTRATO = {'clt': 'CLT', 'estagio': 'Estágio', 'temporario': 'Temporário'}
PRIORIDADES = {'baixa': 'Baixa', 'normal': 'Normal', 'alta': 'Alta', 'urgente': 'Urgente'}
STATUS_PROP = {'enviada': 'Enviada', 'aceita': 'Aceita', 'recusada': 'Recusada'}
