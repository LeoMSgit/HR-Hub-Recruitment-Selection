"""Histórico, confirmações e ações de etapa/candidato.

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
def dlg_historico(holder, v=None):
    if negar('historico', v):
        return
    ids = {x['id'] for x in VG()}
    d, card = novo_dialogo(holder, t('Histórico') + (f" — {v['titulo']}" if v else ''), 560)
    itens = [h for h in HISTORICO if (v is None and (h['vaga_id'] in ids or (h['vaga_id'] is None and pode('admin.cadastros'))))
             or (v is not None and h['vaga_id'] == v['id'])]
    with card:
        if not itens:
            vazio(t('Nenhuma alteração registrada.'))
        with ui.column().classes('w-full gap-2 max-h-[60vh] overflow-y-auto'):
            for h in itens:
                with ui.row().classes('w-full no-wrap items-start'):
                    ui.icon('history', color='indigo-4')
                    with ui.column().classes('gap-0'):
                        ui.label(h['txt']).classes('text-[14px]')
                        ui.label(h['quando'].strftime('%d/%m/%Y %H:%M')).classes('muted text-xs')
        with ui.row().classes('w-full justify-end'):
            ui.button(t('Fechar'), on_click=d.close).props('flat no-caps')
    d.open()
def dlg_confirmar(holder, titulo, texto, rotulo, ao_confirmar):
    d, card = novo_dialogo(holder, titulo, 460)
    with card:
        ui.label(texto).classes('text-[14px] whitespace-pre-line')
    def ok():
        d.close()
        ao_confirmar()
    botoes(d, card, rotulo, ok)
    d.open()
def tentar_avancar(holder, v, depois):
    if negar('vaga.etapa', v):
        return
    pode, motivo, destino = pode_avancar(v)
    if not pode:
        ui.notify(motivo, type='warning')
        if destino:
            ui.navigate.to(destino)
        return
    etapa_ini = v['etapa']
    prox = t(ETAPAS[etapa_ini])
    def go():
        if v not in VAGAS or v['etapa'] != etapa_ini:
            _avisar(t('A etapa desta vaga mudou enquanto a confirmação estava aberta. Nada foi alterado.'), 'warning')
            depois(v['id'] if v in VAGAS else None)
            return
        if not pode_avancar(v)[0]:
            ui.notify(pode_avancar(v)[1], type='warning')
            return
        if mudar_etapa(v, v['etapa'] + 1):
            ui.notify(f"{v['titulo']} → {prox}", type='positive')
        depois(v['id'] if v in VAGAS else None)
    if etapa_ini + 1 == E_CONCLUIDA:  # última etapa: mostra o que está sendo encerrado
        ok_apr = sum(1 for a in v['aprovacoes'] if a['ok'])
        texto = t('Concluir a vaga {titulo}?\nPosições preenchidas: {preenchidas} de {posicoes}.\n'
                  'Aprovações da contratação registradas: {ok_apr}/{total}.\n'
                  'A vaga sai de “em andamento” e passa a contar nos indicadores de vagas concluídas. '
                  'Se precisar, é possível voltar a etapa depois.',
                  titulo=v['titulo'], preenchidas=preenchidas(v), posicoes=v['posicoes'], ok_apr=ok_apr,
                  total=len(v['aprovacoes']))
        dlg_confirmar(holder, t('Concluir vaga'), texto, t('Concluir vaga'), go)
        return
    dlg_confirmar(holder, t('Avançar etapa'), t('Mover {titulo} de “{v}” para “{prox}”?', titulo=v['titulo'], v=t(ETAPAS[v['etapa'] - 1]), prox=prox),
                  t('Avançar'), go)
def executar_acao(holder, v, depois, selecionar=None):
    """O que acontece ao clicar na próxima ação da vaga — o mesmo em todas as telas."""
    e = v['etapa']
    if not ativa(v) and not concluida(v):
        ui.notify(t('Vaga {lower}', lower=t(SITUACOES[sit(v)].lower())) + (f": {v['motivo_situacao']}" if v.get('motivo_situacao') else '') + t('. Use “Reativar vaga” no menu ··· para retomar.'), type='warning', multi_line=True)
    elif e == E_PROPOSTA:
        ui.navigate.to('/aprovacoes')
    elif e == E_SELECAO:
        ui.navigate.to(f"/ats?vaga_id={v['id']}")
    elif e == E_CONCLUIDA:
        ui.notify(t('Processo concluído.'))
    elif e <= E_VALIDACAO and not pode_avancar(v)[0]:
        if selecionar:
            selecionar(v['id'])
            ui.notify(t('Conclua o checklist no painel “Detalhes da solicitação”.'), type='warning')
        else:
            ui.navigate.to(f"/?vaga_sel={v['id']}")
    else:
        tentar_avancar(holder, v, depois)
def rotulo_botao(v):
    if not ativa(v) and not concluida(v):
        return (t('Reativar para continuar') if sit(v) == SIT_ESPERA else t('Vaga cancelada'))
    return {E_RECEBIDA: 'Enviar para validação RH', E_VALIDACAO: 'Iniciar alinhamento e abertura',
            E_ABERTURA: 'Publicar vaga', E_SELECAO: 'Abrir painel de seleção',
            E_PROPOSTA: 'Abrir aprovações da contratação', E_CONCLUIDA: 'Processo concluído'}[v['etapa']]
def remover_cand(holder, c, depois):
    if negar('cand.gerenciar', vaga(c['vaga_id'])):
        return
    def go():
        if c not in CANDIDATOS:
            return
        if not excluir('cand', c):
            depois()
            return
        CANDIDATOS.remove(c)
        for e in [e for e in ENTREVISTAS if e['cand_id'] == c['id']]:
            enfileirar_cancelamento(e)
        ENTREVISTAS[:] = [e for e in ENTREVISTAS if e['cand_id'] != c['id']]
        log(f"{c['nome']} removido(a) do processo (exclusão definitiva)", c['vaga_id'])
        ui.notify(t('{nome} excluído(a).', nome=c['nome']))
        depois()
    dlg_confirmar(holder, t('Excluir candidato'),
                  t('Excluir {nome} definitivamente? As entrevistas dele também serão apagadas.\nPara manter o registro, use “Reprovar” ou “Registrar desistência”.', nome=c['nome']), t('Excluir'), go)
def mover_ui(c, col, depois, holder=None):
    """Move o candidato de coluna. Para 'Contratado', pede confirmação mostrando o efeito (v0.26)."""
    if negar('cand.gerenciar', vaga(c['vaga_id'])):
        return
    def executar():
        r = mover_cand(c, col)
        if r:
            ui.notify(f"{c['nome']} → {COLUNAS[col][0]}")
        if r is not None:
            depois()
    if col != COL_CONTRATADO or c['col'] == COL_CONTRATADO or not cand_ativo(c):
        executar()
        return
    v = vaga(c['vaga_id'])
    posicoes = int((v or {}).get('posicoes') or 1)
    if not proposta_aceita(c) or (v and preenchidas(v) >= posicoes):
        executar()  # a própria regra explica por que recusa; confirmar aqui só confundiria
        return
    p = proposta(c) or {}
    apos = preenchidas(v) + 1 if v else 1
    linhas = [t('Mover {nome} para “Contratado”?', nome=c['nome'])]
    if p.get('salario') is not None and pode('cand.dados', v):
        linhas.append(t('Proposta aceita: {salario}, início em {inicio}.', salario=moeda(p['salario']), inicio=fmt(p.get('inicio'))))
    if v and apos >= posicoes:
        if v['etapa'] == E_PROPOSTA and ativa(v) and v['aprovacoes'] and not aprov_pendentes(v):
            linhas.append(t('Esta é a última posição ({apos} de {posicoes}): a vaga será CONCLUÍDA automaticamente.', apos=apos, posicoes=posicoes))
        else:
            linhas.append(t('Todas as posições ficam preenchidas ({apos} de {posicoes}). A vaga só poderá ser concluída '
                            'quando estiver em “Proposta e aprovações” com todas as aprovações da contratação registradas.', apos=apos, posicoes=posicoes))
    else:
        linhas.append(t('Posições preenchidas depois desta contratação: {apos} de {posicoes}.', apos=apos, posicoes=posicoes))
    dlg_confirmar(holder if holder is not None else ui.element('div'), t('Confirmar contratação'), '\n'.join(linhas),
                  t('Confirmar contratação'), executar)
def menu_candidato(holder, c, depois, no_painel=False, ficha=False):
    """Mesmo menu de ações do candidato no painel e na lista de candidatos."""
    with ui.menu():
        v = vaga(c['vaga_id'])
        if not ficha:
            ui.menu_item(t('Abrir ficha do candidato'), lambda c=c: abrir_ficha(c))
        if cand_ativo(c):
            if c['col'] < COL_CONTRATADO:
                ui.menu_item(t('Mover para {v}', v=t(COLUNAS[c['col'] + 1][0])), lambda c=c: mover_ui(c, c['col'] + 1, depois, holder))
            if c['col'] > 0:
                ui.menu_item(t('Voltar para {v}', v=t(COLUNAS[c['col'] - 1][0])), lambda c=c: mover_ui(c, c['col'] - 1, depois, holder))
            ui.menu_item(t('Agendar entrevista'), lambda c=c: dlg_entrevista(holder, depois, c))
            ui.menu_item(t('Entrevistas e pareceres'), lambda c=c: dlg_pareceres_cand(holder, c, depois))
            if c['col'] >= COL_PROPOSTA:
                ui.menu_item(t('Proposta') + (f" ({t(STATUS_PROP[proposta(c)['status']])})" if proposta(c) else ''),
                             lambda c=c: dlg_proposta(holder, c, depois))
            ui.separator()
            ui.menu_item(t('Reprovar'), lambda c=c: dlg_encerrar_cand(holder, c, ST_REPROVADO, depois))
            ui.menu_item(t('Registrar desistência'), lambda c=c: dlg_encerrar_cand(holder, c, ST_DESISTENTE, depois))
        else:
            ui.menu_item(t('Reativar candidato'), lambda c=c: reativar_cand_ui(c, depois))
        if not no_painel and v and v['etapa'] in RECRUTAMENTO and not cancelada(v):
            ui.menu_item(t('Abrir no painel da vaga'), lambda c=c: ui.navigate.to(f"/ats?vaga_id={c['vaga_id']}"))
        ui.separator()
        ui.menu_item(t('Excluir definitivamente'), lambda c=c: remover_cand(holder, c, depois))
def voltar_etapa(holder, v, depois):
    if negar('vaga.etapa', v):
        return
    if v['etapa'] <= E_RECEBIDA:
        return
    if cancelada(v):
        ui.notify(t('Vaga cancelada: reative antes de mudar a etapa.'), type='warning')
        return
    etapa_ini = v['etapa']
    ant = t(ETAPAS[etapa_ini - 2])
    aviso = t('\nO controle de aprovações da contratação será descartado.') if etapa_ini == E_PROPOSTA else ''
    def go():
        if v not in VAGAS or v['etapa'] != etapa_ini:
            _avisar(t('A etapa desta vaga mudou enquanto a confirmação estava aberta. Nada foi alterado.'), 'warning')
            depois(v['id'] if v in VAGAS else None)
            return
        if mudar_etapa(v, v['etapa'] - 1, 'retorno manual'):
            ui.notify(t('{titulo} voltou para {ant}.', titulo=v['titulo'], ant=ant))
        depois(v['id'] if v in VAGAS else None)
    dlg_confirmar(holder, t('Voltar etapa'), t('Retornar {titulo} para “{ant}”?{aviso}', titulo=v['titulo'], ant=ant, aviso=aviso), t('Voltar'), go)
 