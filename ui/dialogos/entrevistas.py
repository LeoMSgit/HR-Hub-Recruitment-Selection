"""Entrevistas: horários, conflitos, .ics, Teams/Bookings, pareceres e agendamento.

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
# Entrevistas: horários, conflitos, agenda (.ics), Teams e Bookings (v0.18)
# ---------------------------------------------------------------------
MODALIDADES = {'teams': 'Online (Teams)', 'presencial': 'Presencial'}
NOTAS = {1: '1', 2: '2', 3: '3', 4: '4', 5: '5'}
RECOMENDACOES = {'avancar': 'Avançar', 'talvez': 'Talvez', 'nao': 'Não avançar'}
COR_REC = {'avancar': ('#e3f6ea', '#1f9d55'), 'talvez': ('#fdf0dc', '#c26c00'), 'nao': ('#fde8e8', '#b42318')}
MODOS_AGENDA = {'manual': 'Manual — colar o link / atalho do Teams', 'teams': 'Automático — Teams (Microsoft Graph)',
                'bookings': 'Automático — Bookings (Microsoft Graph)'}
def hhmm(x):
    """Normaliza horários ('9:5', '09:05:00', timedelta do MySQL) para 'HH:MM'."""
    if hasattr(x, 'total_seconds'):
        m = int(x.total_seconds() // 60)
        return f'{m // 60:02d}:{m % 60:02d}'
    p = str(x or '').split(':')
    if len(p) >= 2 and p[0].strip().isdigit() and p[1][:2].isdigit():
        return f'{int(p[0]):02d}:{int(p[1][:2]):02d}'
    return str(x or '')
def minutos(x):
    h = hhmm(x)
    try:
        return int(h[:2]) * 60 + int(h[3:5])
    except ValueError:
        return 0
def nomes_entrevistadores(e):
    return [(usuario(uid) or {}).get('nome', 'Usuário removido') for uid in (e.get('entrevistadores') or [])]
def opcoes_entrevistadores(atuais=()):
    ops = {u['id']: u['nome'] for u in USUARIOS if u['ativo'] and u['perfil'] != 'DEV'}
    for uid in atuais:
        if uid not in ops and usuario(uid):
            ops[uid] = f"{usuario(uid)['nome']} (inativo)"
    return ops
def conflitos_ent(cand_id, data, ini, fim, entrevistadores, ignorar=None):
    """Lista de avisos de sobreposição para o candidato (mesma pessoa) e para cada entrevistador."""
    a, b = minutos(ini), minutos(fim)
    c0 = cand(cand_id)
    pid = c0.get('pessoa_id') if c0 else None
    avisos = []
    for e in ENTREVISTAS:
        if e is ignorar or e['data'] != data or not (minutos(e['inicio']) < b and a < minutos(e['fim'])):
            continue
        ce = cand(e['cand_id'])
        hora = f"{hhmm(e['inicio'])}–{hhmm(e['fim'])}"
        if ce and (ce['id'] == cand_id or (pid and ce.get('pessoa_id') == pid)):
            vg = vaga(ce['vaga_id'])
            avisos.append(f"O candidato já tem entrevista das {hora}" + (f" ({vg['titulo']})." if vg else '.'))
        for uid in set(entrevistadores) & set(e.get('entrevistadores') or []):
            avisos.append(f"{(usuario(uid) or {}).get('nome', 'Entrevistador')} já entrevista "
                          f"{ce['nome'] if ce else 'outro candidato'} das {hora}.")
    return avisos
def ja_ocorreu(e):
    agora = datetime.now()
    return e['data'] < agora.date() or (e['data'] == agora.date() and hhmm(e['inicio']) <= agora.strftime('%H:%M'))
def pareceres_de(e):
    return [p for p in PARECERES if p['entrevista_id'] == e['id']]
def pode_parecer(e):
    u = sessao()
    c = cand(e['cand_id'])
    if not u or not c or not ja_ocorreu(e):
        return False
    return u['id'] in (e.get('entrevistadores') or []) or pode('entrevista.gerenciar', vaga(c['vaga_id']))
def assunto_ent(c, v, tipo):
    return f"{tipo} — {c['nome'] if c else 'Candidato'}" + (f" ({v['titulo']})" if v else '')
def link_nova_reuniao(assunto, data, ini, fim, emails, texto=''):
    """Atalho oficial do Teams que abre o formulário 'Nova reunião' já preenchido (não precisa de integração)."""
    from urllib.parse import quote, urlencode
    q = {'subject': assunto, 'startTime': f'{data.isoformat()}T{hhmm(ini)}:00-03:00',
         'endTime': f'{data.isoformat()}T{hhmm(fim)}:00-03:00'}
    if emails:
        q['attendees'] = ','.join(emails)
    if texto:
        q['content'] = texto
    return 'https://teams.microsoft.com/l/meeting/new?' + urlencode(q, quote_via=quote)
def _utc_ics(data, hm):
    from datetime import timezone
    base = datetime.combine(data, datetime.strptime(hhmm(hm), '%H:%M').time())
    try:
        from zoneinfo import ZoneInfo
        return base.replace(tzinfo=ZoneInfo('America/Sao_Paulo')).astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    except Exception:  # noqa: BLE001 — Windows sem tzdata: São Paulo é UTC-3
        return (base + timedelta(hours=3)).strftime('%Y%m%dT%H%M%SZ')
def _ics_txt(s):
    return (s or '').replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\n', '\\n')
def baixar_ics(lista, nome='agenda_entrevistas.ics'):
    """Arquivo de calendário (Outlook, Teams, Google). Funciona sem integração."""
    if not lista:
        ui.notify(t('Nenhuma entrevista para exportar.'), type='warning')
        return
    agora = datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')
    linhas = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//MCB HR&GA//Central de RH//PT', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH']
    for e in lista:
        c = cand(e['cand_id'])
        v = vaga(c['vaga_id']) if c else None
        local = e['teams'] if e.get('modalidade', 'teams') == 'teams' else (e.get('local') or 'Presencial')
        desc = (f"Candidato: {c['nome'] if c else '—'}\nVaga: {v['titulo'] if v else '—'}\n"
                f"Entrevistadores: {', '.join(nomes_entrevistadores(e)) or 'a definir'}"
                + (f"\nEntrar no Teams: {e['teams']}" if e.get('teams') else ''))
        linhas += ['BEGIN:VEVENT', f"UID:entrevista-{e['id']}@central-rh", f'DTSTAMP:{agora}',
                   f"DTSTART:{_utc_ics(e['data'], e['inicio'])}", f"DTEND:{_utc_ics(e['data'], e['fim'])}",
                   f'SUMMARY:{_ics_txt(assunto_ent(c, v, e["tipo"]))}', f'DESCRIPTION:{_ics_txt(desc)}',
                   f'LOCATION:{_ics_txt(local)}'] + ([f"URL:{e['teams']}"] if e.get('teams') else []) + ['END:VEVENT']
    linhas.append('END:VCALENDAR')
    dados = ('\r\n'.join(linhas) + '\r\n').encode('utf-8')
    if hasattr(ui.download, 'content'):
        ui.download.content(dados, nome, 'text/calendar')
    else:
        ui.download(dados, nome)
# ---- integração (fica parada até ser configurada)
def integracao_ativa():
    return PARAM.get('agenda_modo') in ('teams', 'bookings') and bool(os.environ.get('GRAPH_CLIENT_SECRET'))
def enfileirar_ent(e):
    """Pede ao Teams/Bookings para criar ou atualizar a reunião desta entrevista (se a integração estiver ativa)."""
    if not integracao_ativa() or not e.get('id'):
        return
    prov = PARAM['agenda_modo']
    if e.get('ext_evento_id'):
        acao = 'atualizar'
    elif e.get('teams'):
        return  # link colado manualmente: não cria outra reunião
    else:
        acao = 'criar'
    try:
        db.enfileirar_integracao(e['id'], acao, e.get('ext_provedor') or prov, e.get('ext_evento_id') or '')
    except Exception as erro:  # noqa: BLE001
        _avisar(t('A entrevista foi salva, mas o pedido ao {title} não: {mensagem_erro}', title=prov.title(), mensagem_erro=db.mensagem_erro(erro)), 'warning')
def enfileirar_cancelamento(e):
    if not e.get('ext_evento_id'):
        return
    try:
        db.enfileirar_integracao(e['id'], 'cancelar', e.get('ext_provedor') or PARAM.get('agenda_modo') or 'teams',
                                 e['ext_evento_id'])
    except Exception as erro:  # noqa: BLE001
        print('Não foi possível pedir o cancelamento da reunião:', erro)
def dados_reuniao(e):
    c = cand(e['cand_id'])
    v = vaga(c['vaga_id']) if c else None
    part = [((usuario(uid) or {}).get('nome', ''), (usuario(uid) or {}).get('email', '')) for uid in (e.get('entrevistadores') or [])]
    if PARAM.get('agenda_convidar_candidato') != '0' and c and c.get('email'):
        part.append((c['nome'], c['email']))
    txt = f"Entrevista: {e['tipo']}\nCandidato: {c['nome'] if c else '—'}\nVaga: {v['titulo'] if v else '—'}"
    return dict(assunto=assunto_ent(c, v, e['tipo']),
                inicio=f"{e['data'].isoformat()}T{hhmm(e['inicio'])}:00", fim=f"{e['data'].isoformat()}T{hhmm(e['fim'])}:00",
                participantes=part, descricao_txt=txt, descricao_html=txt.replace('\n', '<br>'),
                candidato=((c['nome'], c['email']) if c else ('', '')),
                online=(e.get('modalidade') or 'teams') == 'teams', local=e.get('local') or '')
def processar_fila_sync():
    """Roda em segundo plano (thread). Retorna os ids das entrevistas atualizadas."""
    import integracao_ms as ms
    p = dict(PARAM)
    segredo = os.environ.get('GRAPH_CLIENT_SECRET', '')
    if not (segredo and p.get('graph_tenant_id') and p.get('graph_client_id')):
        return []
    itens = db.pendentes_integracao(20)
    if not itens:
        return []
    tok = ms.obter_token(p['graph_tenant_id'], p['graph_client_id'], segredo)
    org, biz = p.get('agenda_organizador') or '', p.get('bookings_business_id') or ''
    afetados = []
    for it in itens:
        try:
            if it['acao'] == 'cancelar':
                if it['provedor'] == 'bookings':
                    ms.cancelar_bookings(tok, biz, it['ext_evento_id'])
                else:
                    ms.cancelar_evento(tok, org, it['ext_evento_id'])
                db.marcar_integracao(it['id'], 'ok')
                continue
            e = next((x for x in ENTREVISTAS if x['id'] == it['entrevista_id']), None)
            if not e:
                db.marcar_integracao(it['id'], 'ok', 'entrevista removida antes da sincronização')
                continue
            info = dados_reuniao(e)
            if it['provedor'] == 'bookings':
                if e.get('ext_evento_id'):
                    ms.atualizar_bookings(tok, biz, e['ext_evento_id'], info)
                    evid, link = e['ext_evento_id'], ''
                else:
                    evid, link = ms.criar_bookings(tok, biz, p.get('bookings_service_id') or None, info)
            else:
                if e.get('ext_evento_id'):
                    ms.atualizar_evento(tok, org, e['ext_evento_id'], info)
                    evid, link = e['ext_evento_id'], ''
                else:
                    evid, link = ms.criar_evento(tok, org, info)
            db.gravar_ext_entrevista(e['id'], it['provedor'], evid, link, 'sincronizado')
            db.marcar_integracao(it['id'], 'ok')
            afetados.append(e['id'])
        except Exception as erro:  # noqa: BLE001
            db.marcar_integracao(it['id'], 'erro', str(erro))
    return afetados
async def processar_fila_async():
    afetados = await run.io_bound(processar_fila_sync)
    for eid in afetados or []:
        novo = db.ler_entrevista(eid)
        e = next((x for x in ENTREVISTAS if x['id'] == eid), None)
        if e is not None and novo:
            e.clear()
            e.update(novo)
    return len(afetados or [])
def dlg_integracao(holder, depois):
    """Configuração da agenda. O segredo do aplicativo fica só na variável de ambiente GRAPH_CLIENT_SECRET."""
    if negar('admin.cadastros'):
        return
    d, card = novo_dialogo(holder, t('Integração com Teams e Bookings'), 620)
    try:
        fila = db.resumo_integracao()
    except Exception:  # noqa: BLE001 — migração 0011 ainda não aplicada
        fila = {}
    with card:
        ui.label(t('No modo manual nada é enviado à Microsoft: o RH usa o atalho “Criar reunião no Teams”, cola o link '
                 'e pode baixar o convite (.ics). Os modos automáticos exigem um aplicativo registrado no Entra ID '
                 'pelo administrador do tenant.')).classes('muted text-xs')
        modo = ui.select({k: t(x) for k, x in MODOS_AGENDA.items()}, value=PARAM.get('agenda_modo') or 'manual', label=t('Modo')).classes('w-full').props('outlined')
        org = ui.input(t('Organizador das reuniões (e-mail da caixa do RH)'), value=PARAM.get('agenda_organizador') or '').classes('w-full').props('outlined')
        with ui.row().classes('w-full no-wrap'):
            ten = ui.input(t('Tenant ID'), value=PARAM.get('graph_tenant_id') or '').classes('flex-1').props('outlined')
            cli = ui.input(t('Client ID do aplicativo'), value=PARAM.get('graph_client_id') or '').classes('flex-1').props('outlined')
        with ui.row().classes('w-full no-wrap'):
            biz = ui.input(t('Bookings: ID do negócio (e-mail da página)'), value=PARAM.get('bookings_business_id') or '').classes('flex-1').props('outlined')
            srv = ui.input(t('Bookings: ID do serviço'), value=PARAM.get('bookings_service_id') or '').classes('flex-1').props('outlined')
        pag = ui.input(t('Página pública do Bookings (opcional, para enviar ao candidato)'), value=PARAM.get('bookings_pagina') or '').classes('w-full').props('outlined')
        conv = ui.switch(t('Convidar o candidato automaticamente (e-mail do cadastro)'),
                         value=PARAM.get('agenda_convidar_candidato') == '1').props('color=indigo-7')
        tem_segredo = bool(os.environ.get('GRAPH_CLIENT_SECRET'))
        ui.label(((t('✔ GRAPH_CLIENT_SECRET definido no servidor.') if tem_segredo else t('✖ GRAPH_CLIENT_SECRET não definido: os modos automáticos ficam parados.')))).classes('text-[13px]').style(
            'color:#1f9d55' if tem_segredo else 'color:#b42318')
        ui.label(t('Fila: ') + (', '.join(f'{k}: {n}' for k, n in fila.items()) or t('vazia'))).classes('muted text-xs')
        async def agora():
            if not integracao_ativa():
                ui.notify(t('Integração inativa (modo manual ou segredo ausente).'), type='warning')
                return
            try:
                n = await processar_fila_async()
                ui.notify(t('{n} entrevista(s) sincronizada(s).', n=n), type='positive')
            except Exception as erro:  # noqa: BLE001
                ui.notify(t('Falha na sincronização: {erro}', erro=erro), type='negative', multi_line=True)
        ui.button(t('Processar fila agora'), icon='sync', on_click=agora).props('flat no-caps color=indigo-7')
    def salvar():
        url = (pag.value or '').strip()
        if url and not url.startswith('https://'):
            ui.notify(t('A página do Bookings deve começar com https://'), type='warning')
            return
        valores = dict(agenda_modo=modo.value, agenda_organizador=(org.value or '').strip().lower(),
                       graph_tenant_id=(ten.value or '').strip(), graph_client_id=(cli.value or '').strip(),
                       bookings_business_id=(biz.value or '').strip(), bookings_service_id=(srv.value or '').strip(),
                       bookings_pagina=url, agenda_convidar_candidato='1' if conv.value else '0')
        if modo.value == 'teams' and not valores['agenda_organizador']:
            ui.notify(t('Informe o e-mail do organizador para o modo Teams.'), type='warning')
            return
        if modo.value == 'bookings' and not valores['bookings_business_id']:
            ui.notify(t('Informe o ID do negócio do Bookings.'), type='warning')
            return
        if _tentar(db.salvar_parametros, valores) is None:
            return
        PARAM.update(valores)
        log(f"Integração de agenda configurada: {MODOS_AGENDA[modo.value]}")
        d.close()
        ui.notify(t('Configuração salva.'), type='positive')
        depois()
    botoes(d, card, t('Salvar'), salvar)
    d.open()
# ---- parecer pós-entrevista
def dlg_parecer(holder, e, depois):
    if not pode_parecer(e):
        ui.notify(t('O parecer fica disponível depois do início da entrevista, para entrevistadores e RH.'), type='warning')
        return
    u = sessao()
    c = cand(e['cand_id'])
    v = vaga(c['vaga_id'])
    atual = next((p for p in PARECERES if p['entrevista_id'] == e['id'] and p['usuario_id'] == u['id']), {})
    d, card = novo_dialogo(holder, t('Parecer — {nome}', nome=c['nome']), 580)
    with card:
        ui.label(f"{e['tipo']} • {fmt(e['data'])} {hhmm(e['inicio'])} • {v['titulo']}").classes('muted text-[13px]')
        ui.label(t('Nota geral (1 a 5)')).classes('text-[13px] font-semibold mt-2')
        nota = ui.toggle(NOTAS, value=atual.get('nota') or 3).props('unelevated toggle-color=indigo-7')
        ui.label(t('Recomendação')).classes('text-[13px] font-semibold mt-2')
        rec = ui.toggle({k: t(x) for k, x in RECOMENDACOES.items()}, value=atual.get('rec') or 'talvez').props('no-caps unelevated toggle-color=indigo-7')
        fortes = ui.textarea(t('Pontos fortes'), value=atual.get('fortes', '')).classes('w-full').props('outlined autogrow maxlength=2000')
        atencao = ui.textarea(t('Pontos de atenção'), value=atual.get('atencao', '')).classes('w-full').props('outlined autogrow maxlength=2000')
        ui.label(t('Cada entrevistador registra o próprio parecer. Salvar de novo substitui o seu parecer anterior.')).classes('muted text-xs')
    def salvar():
        if e not in ENTREVISTAS:
            _avisar(t('Esta entrevista foi cancelada por outra pessoa. Nada foi gravado.'), 'warning')
            d.close()
            depois()
            return
        p = dict(entrevista_id=e['id'], usuario_id=u['id'], autor=u['nome'], nota=int(nota.value), rec=rec.value,
                 fortes=(fortes.value or '').strip(), atencao=(atencao.value or '').strip(),
                 quando=datetime.now().replace(microsecond=0))
        if _tentar(db.salvar_parecer, p) is None:
            return
        PARECERES[:] = [x for x in PARECERES if not (x['entrevista_id'] == e['id'] and x['usuario_id'] == u['id'])]
        PARECERES.insert(0, p)
        log(f"Parecer registrado: {c['nome']} — {RECOMENDACOES[p['rec']]} (nota {p['nota']})", c['vaga_id'])
        d.close()
        ui.notify(t('Parecer salvo.'), type='positive')
        depois()
    botoes(d, card, t('Salvar parecer'), salvar)
    d.open()
def resumo_pareceres(e):
    for p in pareceres_de(e):
        bg, fg = COR_REC.get(p['rec'], ('#eef0f7', '#45435e'))
        with ui.row().classes('items-center gap-2 mt-1 no-wrap'):
            ui.label('★' * p['nota'] + '☆' * (5 - p['nota'])).classes('text-[13px]').style('color:#c26c00')
            ui.label(t(RECOMENDACOES.get(p['rec'], p['rec']))).classes('pill').style(f'background:{bg};color:{fg}')
            ui.label(p['autor']).classes('muted text-[11px]')
        if p['fortes']:
            ui.label(t('Pontos fortes: {fortes}', fortes=p['fortes'])).classes('text-[12px] whitespace-pre-line')
        if p['atencao']:
            ui.label(t('Atenção: {atencao}', atencao=p['atencao'])).classes('text-[12px] whitespace-pre-line')
def dlg_pareceres_cand(holder, c, depois):
    ents = sorted((e for e in ENTREVISTAS if e['cand_id'] == c['id']), key=lambda e: (e['data'], hhmm(e['inicio'])), reverse=True)
    d, card = novo_dialogo(holder, t('Entrevistas e pareceres — {nome}', nome=c['nome']), 640)
    with card:
        if not ents:
            vazio(t('Nenhuma entrevista registrada para esta candidatura.'))
        with ui.column().classes('w-full gap-2 max-h-[60vh] overflow-y-auto'):
            for e in ents:
                with ui.column().classes('w-full gap-0 p-3 rounded').style('background:#f7f7fb'):
                    with ui.row().classes('w-full items-center no-wrap'):
                        with ui.column().classes('gap-0 flex-1 min-w-0'):
                            ui.label(f"{e['tipo']} • {fmt(e['data'])} {hhmm(e['inicio'])}–{hhmm(e['fim'])}").classes('font-semibold text-[13px]')
                            ui.label(t('Entrevistadores: ') + (', '.join(nomes_entrevistadores(e)) or t('a definir'))).classes('muted text-[11px]')
                        if pode_parecer(e):
                            ui.button(t('Registrar parecer'), icon='rate_review',
                                      on_click=lambda e=e: (d.close(), dlg_parecer(holder, e, depois))).props('no-caps outline dense color=indigo-7')
                    if not pareceres_de(e):
                        ui.label((t('Sem parecer.') if ja_ocorreu(e) else t('Entrevista ainda não aconteceu.'))).classes('muted text-[12px] mt-1')
                    resumo_pareceres(e)
        with ui.row().classes('w-full justify-end'):
            ui.button(t('Fechar'), on_click=d.close).props('flat no-caps')
    d.open()
# ---- validações do formulário (v0.26): mostradas junto ao campo
def _erro_data_ent(valor, ent=None):
    try:
        d = date.fromisoformat(valor)
    except (TypeError, ValueError):
        return t('Informe uma data válida')
    if d < hoje() and not (ent and d == ent['data']):
        return t('Esta data já passou')
    return None
def _erro_hora_ini(valor, data_txt, ent=None):
    hi = hhmm(valor)
    if len(hi) != 5:
        return t('Informe o horário de início')
    try:
        d = date.fromisoformat(data_txt)
        agora_passou = datetime.combine(d, datetime.strptime(hi, '%H:%M').time()) <= datetime.now()
    except (TypeError, ValueError):
        return None
    mudou = not ent or (d, hi) != (ent['data'], hhmm(ent['inicio']))
    return (t('Este horário já passou') if mudou and agora_passou else None)
def _erro_hora_fim(valor, ini_txt):
    hf, hi = hhmm(valor), hhmm(ini_txt)
    if len(hf) != 5:
        return t('Informe o horário de término')
    return (t('O fim deve ser depois do início') if len(hi) == 5 and hf <= hi else None)
def _erro_link_teams(valor, modo):
    val = (valor or '').strip()
    if modo == 'teams' and val and not (val.startswith('https://teams.microsoft.com/') or val.startswith('https://teams.live.com/')):
        return t('O link deve começar com https://teams.microsoft.com/')
    return None
# ---- formulário de agendamento
def dlg_entrevista(holder, depois, c=None, ent=None):
    if negar('entrevista.gerenciar'):
        return
    lista = [c] if c else [k for k in CS_ativos() if k['col'] < COL_CONTRATADO]
    if ent:
        lista = [cand(ent['cand_id'])]
    lista = [k for k in lista if k and cand_ativo(k) and pode('entrevista.gerenciar', vaga(k['vaga_id']))]
    if not lista:
        ui.notify(t('Nenhum candidato ativo disponível para o seu perfil.'), type='warning')
        return
    e = ent or {}
    versao_ini = ent.get('versao') if ent else None
    u = sessao()
    ent_ini = list(e.get('entrevistadores') or ([u['id']] if u and u['perfil'] != 'DEV' else []))
    d, card = novo_dialogo(holder, (t('Reagendar entrevista') if ent else t('Agendar entrevista')), 600)
    with card:
        ck = ui.select({k['id']: f"{k['nome']} — {vaga(k['vaga_id'])['titulo']}" for k in lista},
                       value=lista[0]['id'], label=t('Candidato')).classes('w-full').props('outlined')
        with ui.row().classes('w-full no-wrap'):
            dt = ui.input(t('Data *'), value=(e.get('data') or hoje() + timedelta(days=1)).isoformat(), validation=lambda x: _erro_data_ent(x, ent)).classes('flex-1').props(
                f'outlined type=date min={hoje().isoformat()}')
            tp = ui.select({x: t(x) for x in com_atual(TIPOS_ENT, e.get('tipo'))}, value=e.get('tipo') or TIPOS_ENT[0], label=t('Tipo')).classes('flex-1').props('outlined')
        with ui.row().classes('w-full no-wrap'):
            ini = ui.input(t('Início *'), value=hhmm(e.get('inicio', '10:00')), validation=lambda x: _erro_hora_ini(x, dt.value, ent)).classes('flex-1').props('outlined type=time')
            fim = ui.input(t('Fim *'), value=hhmm(e.get('fim', '10:30')), validation=lambda x: _erro_hora_fim(x, ini.value)).classes('flex-1').props('outlined type=time')
            ini.on_value_change(lambda _: fim.validate())
            dt.on_value_change(lambda _: ini.validate())
        quem = ui.select(opcoes_entrevistadores(ent_ini), value=ent_ini, multiple=True, label=t('Entrevistadores')).classes('w-full').props(
            'outlined use-chips')
        with ui.row().classes('w-full no-wrap items-center'):
            mod = ui.select({k: t(x) for k, x in MODALIDADES.items()}, value=e.get('modalidade') or 'teams', label=t('Modalidade')).classes('w-48').props('outlined')
            local = ui.input(t('Local (sala / endereço)'), value=e.get('local', ''), validation=lambda x: t('Informe o local da entrevista presencial') if (mod.value == 'presencial' and len((x or '').strip()) < 2) else None).classes('flex-1').props('outlined maxlength=160')
        link = ui.input(t('Link do Teams'), value=e.get('teams', ''), validation=lambda x: _erro_link_teams(x, mod.value),
                        placeholder='https://teams.microsoft.com/...').classes('w-full').props('outlined')
        def mostrar_campos():
            local.set_visibility(mod.value == 'presencial')
            link.set_visibility(mod.value == 'teams')
            bt_teams.set_visibility(mod.value == 'teams')
            bt_pres.set_visibility(mod.value == 'presencial')
            dica.set_text('Abre o convite no Outlook com endereço, horário, entrevistadores e candidato.'
                          if mod.value == 'presencial' else
                          ('Abre o Teams com assunto, horário, entrevistadores e candidato preenchidos.' if not integracao_ativa() else
                           f"Integração automática ativa: sem link, a reunião é criada pelo {PARAM['agenda_modo'].title()}."))
        def abrir_teams():
            k = cand(ck.value)
            try:
                data = date.fromisoformat(dt.value)
            except (TypeError, ValueError):
                ui.notify(t('Informe a data antes.'), type='warning')
                return
            emails = emails_convite(k, quem.value)
            v = vaga(k['vaga_id']) if k else None
            ui.navigate.to(link_nova_reuniao(assunto_ent(k, v, tp.value), data, ini.value, fim.value, emails,
                                             f"Entrevista de {k['nome'] if k else ''}"), new_tab=True)
            ui.notify(t('Crie a reunião no Teams e cole o link aqui.'), type='info')
        def abrir_presencial():
            k = cand(ck.value)
            try:
                data = date.fromisoformat(dt.value)
            except (TypeError, ValueError):
                ui.notify(t('Informe a data antes.'), type='warning')
                return
            endereco = (local.value or '').strip()
            if len(endereco) < 2:
                ui.notify(t('Informe o endereço / sala antes de abrir o convite.'), type='warning')
                return
            v = vaga(k['vaga_id']) if k else None
            ui.navigate.to(link_convite_presencial(assunto_ent(k, v, tp.value), data, ini.value, fim.value,
                                                   emails_convite(k, quem.value), endereco,
                                                   f"Entrevista presencial de {k['nome'] if k else ''}\nLocal: {endereco}"), new_tab=True)
            ui.notify(t('Confira o convite no Outlook e clique em Enviar.'), type='info')
        with ui.row().classes('w-full items-center gap-2') as atalho:
            bt_teams = ui.button(t('Criar reunião no Teams'), icon='video_call', on_click=abrir_teams).props('outline no-caps dense color=indigo-7')
            bt_pres = ui.button(t('Criar convite presencial'), icon='place', on_click=abrir_presencial).props('outline no-caps dense color=indigo-7')
            dica = ui.label('').classes('muted text-xs')
        mod.on_value_change(lambda _: (mostrar_campos(), [w.validate() for w in (local, link) if w.error]))
        mostrar_campos()
        aviso = ui.label('').classes('text-[13px]').style('color:#c26c00;white-space:pre-line')
    def validar():
        if not validar_campos(dt, ini, fim, local, link):
            aviso_campos()
            return None
        try:
            data = date.fromisoformat(dt.value)
        except (TypeError, ValueError):
            ui.notify(t('Informe uma data válida.'), type='warning')
            return None
        hi, hf = hhmm(ini.value), hhmm(fim.value)
        if len(hi) != 5 or len(hf) != 5 or hf <= hi:
            ui.notify(t('O horário de fim deve ser depois do início.'), type='warning')
            return None
        mudou = not ent or (data, hi) != (ent['data'], hhmm(ent['inicio']))
        if mudou and datetime.combine(data, datetime.strptime(hi, '%H:%M').time()) <= datetime.now():
            ui.notify(t('Não é possível agendar entrevista em data ou horário que já passou.'), type='warning')
            return None
        lk = (link.value or '').strip() if mod.value == 'teams' else (e.get('teams') or '')
        if mod.value == 'teams' and lk and not lk.startswith('https://teams.microsoft.com/') and not lk.startswith('https://teams.live.com/'):
            ui.notify(t('O link deve começar com https://teams.microsoft.com/'), type='warning')
            return None
        if mod.value == 'presencial' and len((local.value or '').strip()) < 2:
            ui.notify(t('Informe o local da entrevista presencial.'), type='warning')
            return None
        k = cand(ck.value)
        if not k or not cand_ativo(k):
            ui.notify(t('Este candidato foi removido ou encerrado por outra pessoa. Feche o formulário.'), type='warning')
            return None
        return dict(cand_id=ck.value, data=data, inicio=hi, fim=hf, tipo=tp.value, teams=lk, modalidade=mod.value,
                    local=(local.value or '').strip() if mod.value == 'presencial' else '',
                    entrevistadores=list(quem.value or [])), k
    def gravar_ent(dados, k):
        if ent and desatualizado(ent, ENTREVISTAS, versao_ini):
            d.close()
            depois()
            return
        if ent:
            ent.update(dados)
            if not gravar('ent', ent):
                d.close()
                depois()
                return
            enfileirar_ent(ent)
            log(f"Entrevista reagendada: {k['nome']} em {fmt(dados['data'])} {dados['inicio']}", k['vaga_id'])
        else:
            nova = dict(id=None, **dados)
            if not gravar('ent', nova):
                return
            ENTREVISTAS.append(nova)
            enfileirar_ent(nova)
            log(f"Entrevista agendada: {k['nome']} em {fmt(dados['data'])} {dados['inicio']}"
                + (f" — {', '.join(nomes_entrevistadores(nova))}" if nova['entrevistadores'] else ''), k['vaga_id'])
        d.close()
        ui.notify(t('Entrevista salva.'), type='positive')
        depois()
    def salvar():
        r = validar()
        if not r:
            return
        dados, k = r
        avisos = conflitos_ent(dados['cand_id'], dados['data'], dados['inicio'], dados['fim'], dados['entrevistadores'], ent)
        if avisos:
            aviso.set_text('⚠ ' + '\n⚠ '.join(avisos))
            dlg_confirmar(holder, t('Conflito de horário'), '\n'.join(avisos) + t('\n\nSalvar mesmo assim?'), t('Salvar mesmo assim'),
                          lambda: gravar_ent(dados, k))
            return
        gravar_ent(dados, k)
    botoes(d, card, t('Salvar'), salvar)
    d.open()
 