"""Dados ilustrativos (só com --exemplo).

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
# Dados ilustrativos (usados só com --exemplo; nomes genéricos por papel)
# =====================================================================
def dados_exemplo():
    areas = AREAS or ['TESTE']
    resp = RESP_USUARIOS[0] if RESP_USUARIOS else None
    h = hoje()
    def v(i, titulo, k, dias, etapa, **kw):
        area = areas[k % len(areas)]
        x = dict(id=i, titulo=titulo, area=area, solicitacao=h - timedelta(days=dias), etapa=etapa,
                 responsavel=resp['nome'] if resp else '', responsavel_id=resp['id'] if resp else None,
                 solicitante=f'Solicitante {area}', solicitante_id=None, motivo='Aumento de quadro', posicoes=1,
                 local='São Paulo - SP', inicio=None, publicada=None, conclusao=None, descricao='', versao=1,
                 situacao=SIT_ATIVA, motivo_situacao='',
                 checklist=[etapa >= E_ABERTURA or (etapa == E_VALIDACAO and n < 2) or n == 0 for n in range(5)],
                 aprovacoes=[])
        if etapa >= E_SELECAO:
            x['inicio'] = x['publicada'] = x['solicitacao'] + timedelta(days=7)
            x['checklist'] = [True] * 5
        if etapa == E_CONCLUIDA:
            x['conclusao'] = h - timedelta(days=4)
        x.update(kw)
        if etapa >= E_PROPOSTA:
            montar_aprovacoes(x)
            for n, a in enumerate(x['aprovacoes']):
                if etapa == E_CONCLUIDA or n < 3:
                    a['ok'], a['data'] = True, h - timedelta(days=2)
        return x
    vagas = [v(1, 'Analista Comercial', 0, 10, E_RECEBIDA), v(2, 'Analista Administrativo', 1, 14, E_VALIDACAO),
             v(3, 'Analista de Logística', 2, 20, E_ABERTURA), v(4, 'Especialista Comercial', 3, 35, E_SELECAO),
             v(5, 'Assistente de RH', 4, 45, E_PROPOSTA), v(6, 'Analista Contábil', 5, 70, E_CONCLUIDA),
             v(7, 'Analista de Compras', 6, 25, E_SELECAO, situacao=SIT_ESPERA, motivo_situacao='Orçamento em revisão')]
    letras = 'ABCDEFGHIJ'
    def c(i, vaga, col, dias, status=ST_ATIVO, motivo=''):
        return dict(id=i, nome=f'Candidato {letras[i - 1]}', email=f'candidato.{letras[i - 1].lower()}@exemplo.com',
                    vaga_id=vaga, col=col, data=h - timedelta(days=dias), tags=['Exemplo'], versao=1,
                    status=status, motivo_saida=motivo)
    cands = [c(1, 4, 0, 6), c(2, 4, 1, 5), c(3, 4, 2, 3), c(4, 5, 2, 4, ST_REPROVADO, 'Perfil técnico abaixo do esperado'),
             c(5, 5, COL_PROPOSTA, 2), c(6, 6, COL_CONTRATADO, 5), c(7, 3, 0, 1), c(8, 4, 1, 7, ST_DESISTENTE, 'Aceitou outra proposta')]
    ents = [dict(id=1, cand_id=1, data=h + timedelta(days=1), inicio='10:00', fim='10:30', tipo='Bate-papo com RH', teams='', versao=1),
            dict(id=2, cand_id=3, data=h + timedelta(days=2), inicio='14:00', fim='14:45', tipo='Entrevista com gestor', teams='', versao=1)]
    return vagas, cands, ents
