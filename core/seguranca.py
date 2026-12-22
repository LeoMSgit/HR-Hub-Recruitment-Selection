"""Sessão, permissões, visibilidade e regras de etapa/situação.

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
# Sessão, permissões e visibilidade
# =====================================================================
def sessao():
    """Usuário logado nesta aba do navegador (ou None)."""
    try:
        uid = app.storage.user.get('uid')
    except Exception:  # noqa: BLE001 — fora de uma requisição
        return None
    return next((u for u in USUARIOS if u['id'] == uid and u['ativo']), None) if uid else None
def perfil_info(codigo_perfil):
    return next((p for p in PERFIS_DB if p['codigo'] == codigo_perfil), dict(codigo=codigo_perfil, nome=codigo_perfil,
                                                                             descricao='', escopo='todas'))
def escopo_depto(u):
    return perfil_info(u['perfil'])['escopo'] == 'departamento'
def e_responsavel(v, u):
    return (v.get('responsavel_id') == u['id']) if v.get('responsavel_id') else v['responsavel'] == u['nome']
def pode(perm, v=None):
    """total: qualquer vaga visível. restrito: RH → vagas que conduz; Gestor/MD → vagas do seu departamento."""
    u = sessao()
    if not u:
        return False
    if u['perfil'] == 'DEV':  # usuário mestre: acesso irrestrito
        return True
    alcance = MATRIZ.get(u['perfil'], {}).get(perm)
    if not alcance:
        return False
    if v is not None and escopo_depto(u) and v['area'] != u['departamento']:
        return False
    if alcance == 'total' or v is None:
        return True
    if escopo_depto(u):
        return v['area'] == u['departamento'] and (perm != 'vaga.editar' or v['etapa'] <= E_VALIDACAO)
    return e_responsavel(v, u)
def negar(perm, v=None):
    """Bloqueia a ação no servidor (mesmo que o botão esteja visível). Retorna True se negado."""
    if pode(perm, v):
        return False
    ui.notify('Seu perfil não tem permissão para esta ação' + (' nesta vaga.' if v else '.'), type='warning')
    return True
def guarda(perm=None):
    """Use no início de cada página: retorna um redirecionamento quando o acesso não é permitido."""
    u = sessao()
    if not u:
        return RedirectResponse('/login')
    agora, ult = time.time(), app.storage.user.get('ultimo') or time.time()
    if agora - ult > minutos_sessao() * 60:
        registrar_acesso('timeout', f'Sessão encerrada por inatividade ({minutos_sessao()} min)')
        app.storage.user.clear()
        return RedirectResponse('/login?inativo=1')
    app.storage.user['ultimo'] = agora
    if u.get('trocar_senha'):
        return RedirectResponse('/trocar-senha')
    if perm and not pode(perm):
        return RedirectResponse('/')
    return None
def VG():
    """Vagas visíveis para o usuário logado."""
    u = sessao()
    if u and escopo_depto(u):
        return [v for v in VAGAS if v['area'] == u['departamento']]
    return VAGAS if u else []
def CS():
    ids = {v['id'] for v in VG()}
    return [c for c in CANDIDATOS if c['vaga_id'] in ids]
def ES():
    ids = {c['id'] for c in CS()}
    return [e for e in ENTREVISTAS if e['cand_id'] in ids]
def vaga_visivel(vid):
    return next((v for v in VG() if v['id'] == vid), None)
def email_cand(c):
    return c['email'] if pode('cand.dados', vaga(c['vaga_id'])) else '•••• (oculto para o seu perfil)'
def cands_da_vaga(vid):
    return [c for c in CANDIDATOS if c['vaga_id'] == vid]
# ---- situação da vaga e status do candidato
def sit(v):
    return v.get('situacao') or SIT_ATIVA
def ativa(v):
    return sit(v) == SIT_ATIVA
def cancelada(v):
    return sit(v) == SIT_CANCELADA
def concluida(v):
    return v['etapa'] == E_CONCLUIDA
def em_andamento(v):
    """Vaga ainda no processo (ativa ou em espera, não concluída, não cancelada)."""
    return not concluida(v) and not cancelada(v)
def filtro_vaga(v, f):
    return {'Em andamento': em_andamento(v), 'Em espera': sit(v) == SIT_ESPERA and not concluida(v),
            'Canceladas': cancelada(v), 'Concluídas': concluida(v), 'Todas': True}[f]
def cand_ativo(c):
    return (c.get('status') or ST_ATIVO) == ST_ATIVO
def CS_ativos():
    return [c for c in CS() if cand_ativo(c)]
def ativos_da_vaga(vid):
    return [c for c in cands_da_vaga(vid) if cand_ativo(c)]
def selecionados(v):
    """Candidatos ativos em Proposta ou Contratado — os que estão no controle de aprovações."""
    return [c for c in ativos_da_vaga(v['id']) if c['col'] >= COL_PROPOSTA]
def codigo(v):
    return f"REQ-{v['solicitacao'].year}-{v['id']:03d}"
def fmt(d):
    return d.strftime('%d/%m/%Y') if d else t('A definir')  # datas sempre DD/MM/AAAA
def acao(v):
    if cancelada(v):
        return 'Cancelada'
    if sit(v) == SIT_ESPERA and not concluida(v):
        return 'Em espera'
    return ACAO[v['etapa'] - 1]
def aprov_pendentes(v):
    return sum(1 for a in v['aprovacoes'] if not a['ok'])
def pode_avancar(v):
    """Retorna (pode, motivo, destino_sugerido)."""
    if v['etapa'] >= E_CONCLUIDA:
        return False, 'Processo já concluído.', None
    if not ativa(v):
        return False, f"Vaga {SITUACOES[sit(v)].lower()}. Reative a vaga antes de avançar.", None
    if v['etapa'] <= E_VALIDACAO and not v['responsavel']:
        return False, 'Defina o Responsável RH antes de avançar.', None
    if v['etapa'] <= E_VALIDACAO:
        falta = [CHECK[k] for k in range(3) if not v['checklist'][k]]
        if falta:
            return False, 'Conclua antes: ' + ', '.join(falta) + '.', None
    if v['etapa'] == E_SELECAO and not selecionados(v):
        return False, 'Mova o candidato escolhido para "Proposta" antes de avançar.', f"/ats?vaga_id={v['id']}"
    if v['etapa'] == E_PROPOSTA:
        if not v['aprovacoes'] or aprov_pendentes(v):
            return False, 'Registre o controle das aprovações da contratação antes de concluir.', '/aprovacoes'
        if preenchidas(v) < int(v['posicoes'] or 1):
            return False, (f"{preenchidas(v)} de {v['posicoes']} posição(ões) preenchida(s). Mova os candidatos com "
                           'proposta aceita para "Contratado" (ou ajuste o número de posições na vaga).'), f"/ats?vaga_id={v['id']}"
    return True, '', None
def _aplicar_etapa(v, nova):
    """Altera a etapa só em memória (sem gravar). Retorna a etapa anterior."""
    ant = v['etapa']
    v['etapa'] = nova
    if nova != ant:
        v['data_etapa'] = hoje()
    if nova >= E_ABERTURA:
        v['checklist'][:3] = [True] * 3
    if nova >= E_SELECAO:
        v['checklist'] = [True] * 5
        v['publicada'] = v['publicada'] or hoje()
        v['inicio'] = v['inicio'] or hoje()
    if nova == E_PROPOSTA and not v['aprovacoes']:
        montar_aprovacoes(v)
    if nova < E_PROPOSTA:
        v['aprovacoes'] = []  # proposta desfeita: o controle recomeça se a vaga voltar à proposta
    v['conclusao'] = hoje() if nova == E_CONCLUIDA else None
    return ant
def _txt_etapa(v, ant, nova, motivo=''):
    return f"{v['titulo']}: {ETAPAS[ant - 1]} → {ETAPAS[nova - 1]}" + (f' ({motivo})' if motivo else '')
def mudar_etapa(v, nova, motivo=''):
    """Muda a etapa e grava a vaga. Retorna True se gravou."""
    ant = _aplicar_etapa(v, nova)
    if not gravar('vaga', v):
        return False
    log(_txt_etapa(v, ant, nova, motivo), v['id'])
    return True
def mudar_situacao(v, nova, motivo=''):
    """Ativa / coloca em espera / cancela a vaga (a etapa não muda). True se gravou."""
    if nova == sit(v) or nova not in SITUACOES or concluida(v):
        return None
    ant = sit(v)
    v['situacao'], v['motivo_situacao'] = nova, ('' if nova == SIT_ATIVA else motivo.strip())
    if not gravar('vaga', v):
        return False
    log(f"{v['titulo']}: {SITUACOES[ant]} → {SITUACOES[nova]}" + (f' ({motivo.strip()})' if motivo.strip() else ''), v['id'])
    return True
def encerrar_cand(c, status, motivo, cancelar_futuras=True):
    """Reprova ou registra desistência. Exclui as entrevistas futuras, se pedido. True se gravou."""
    if status not in (ST_REPROVADO, ST_DESISTENTE) or not cand_ativo(c):
        return None
    futuras = [e for e in ENTREVISTAS if e['cand_id'] == c['id'] and e['data'] >= hoje()] if cancelar_futuras else []
    c['status'], c['motivo_saida'], c['data'] = status, motivo.strip(), hoje()
    try:
        db.encerrar_candidato(c, futuras)
    except db.Conflito:
        recarregar('cand', c)
        _avisar(MSG_CONFLITO, 'warning')
        return False
    except Exception as erro:  # noqa: BLE001
        recarregar('cand', c)
        _avisar(f'Erro ao salvar no MySQL — a alteração NÃO foi gravada: {db.mensagem_erro(erro)}')
        return False
    for e in futuras:
        enfileirar_cancelamento(e)
    ENTREVISTAS[:] = [e for e in ENTREVISTAS if e not in futuras]
    log(f"{c['nome']}: {STATUS_CAND[status].lower()}" + (f' ({motivo.strip()})' if motivo.strip() else '')
        + (f' — {len(futuras)} entrevista(s) cancelada(s)' if futuras else ''), c['vaga_id'])
    return True
def reativar_cand(c):
    if cand_ativo(c):
        return None
    ant = c['status']
    c['status'], c['motivo_saida'], c['data'] = ST_ATIVO, '', hoje()
    if not gravar('cand', c):
        return False
    log(f"{c['nome']}: reativado(a) (estava {STATUS_CAND[ant].lower()})", c['vaga_id'])
    return True
def registrar_aprovacao(v):
    """Registra (controle) a próxima aprovação pendente. Retorna o papel, ou None se nada foi gravado."""
    pend = next((a for a in v['aprovacoes'] if not a['ok']), None)
    if not pend:
        return None
    pend['ok'], pend['data'] = True, hoje()
    if not gravar('vaga', v):
        return None
    log(f"{v['titulo']}: aprovação de {pend['papel']} ({pend['pessoa']}) registrada — conforme Approvals", v['id'])
    return pend['papel']
def reiniciar_aprovacoes(v):
    """Recomeça o controle (ex.: proposta renegociada). True se gravou."""
    montar_aprovacoes(v)
    if not gravar('vaga', v):
        return False
    log(f"{v['titulo']}: controle de aprovações da contratação reiniciado", v['id'])
    return True
def mover_cand(c, col):
    """None = nada a fazer; True = movido e gravado; False = não gravado (conflito/erro)."""
    if not 0 <= col <= 4 or col == c['col'] or not cand_ativo(c):
        return None
    if col == COL_CONTRATADO:
        v0 = vaga(c['vaga_id'])
        if not proposta_aceita(c):
            _avisar(f"Registre a proposta aceita de {c['nome']} antes de mover para Contratado (menu do candidato → Proposta).", 'warning')
            return None
        if v0 and preenchidas(v0) >= int(v0['posicoes'] or 1):
            _avisar(f"Todas as {v0['posicoes']} posição(ões) desta vaga já estão preenchidas. "
                    'Ajuste o número de posições na vaga, se for o caso.', 'warning')
            return None
    ant = c['col']
    c['col'], c['data'] = col, hoje()
    if not gravar('cand', c):
        return False
    log(f"{c['nome']}: {COLUNAS[ant][0]} → {COLUNAS[col][0]}", c['vaga_id'])
    if col == COL_CONTRATADO:
        fechar_se_completa(vaga(c['vaga_id']))
    return True
def entrevistas_futuras():
    h = hoje()
    return sorted((e for e in ES() if e['data'] >= h), key=lambda e: (e['data'], e['inicio']))
def entrevistas_semana():
    h = hoje()
    ini = h - timedelta(days=h.weekday())
    return [e for e in ES() if ini <= e['data'] < ini + timedelta(days=7)]
def tempo_medio():
    c = [v for v in VG() if concluida(v) and v['conclusao']]
    from core.idioma import t  # import local: evita import circular
    return t('{n} dias', n=round(sum((v['conclusao'] - v['solicitacao']).days for v in c) / len(c))) if c else '—'
def iniciais(n):
    return ''.join(p[0] for p in n.split()[:2]).upper()
def cor_av(n):
    return CORES_AV[sum(map(ord, n)) % len(CORES_AV)]
 