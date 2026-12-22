"""Diálogos de vaga, situação e inclusão de candidatos.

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
# Diálogos reutilizáveis
# =====================================================================
def novo_dialogo(holder, titulo, largura=520):
    with holder:
        d = ui.dialog()
    with d:
        card = ui.card().classes('max-w-[95vw]').style(f'width:{largura}px')
    with card:
        ui.label(titulo).classes('text-xl font-bold')
    return d, card
def botoes(d, card, rotulo, ao_salvar):
    with card:
        with ui.row().classes('w-full justify-end mt-2'):
            ui.button(t('Cancelar'), on_click=d.close).props('flat no-caps')
            ui.button(rotulo, on_click=ao_salvar).props('no-caps unelevated color=indigo-7')
def com_atual(opcoes, atual):
    """Inclui o valor atual nas opções (ex.: departamento desativado), para o select não quebrar."""
    return list(opcoes) + ([atual] if atual and atual not in opcoes else [])
def opcoes_responsavel(v=None):
    """{id: nome} dos usuários que podem conduzir vagas (+ o atual, se estiver inativo)."""
    ops = {u['id']: u['nome'] for u in RESP_USUARIOS}
    if v and v.get('responsavel_id') and v['responsavel_id'] not in ops:
        ops[v['responsavel_id']] = f"{v['responsavel']} (inativo)"
    return ops
def opcoes_solicitante(area, v=None):
    """{id: nome} dos usuários ativos do departamento (+ o atual). None = solicitante não é usuário."""
    ops = {None: t('— não é usuário do portal —')}
    ops.update({u['id']: u['nome'] for u in USUARIOS if u['ativo'] and u['departamento'] == area and u['perfil'] != 'DEV'})
    if v and v.get('solicitante_id') and v['solicitante_id'] not in ops:
        ops[v['solicitante_id']] = v['solicitante']
    return ops
def dlg_vaga(holder, depois, v=None):
    if negar('vaga.editar' if v else 'vaga.criar', v):
        return
    u = sessao()
    define_resp = pode('vaga.responsavel') or (u and MATRIZ.get(u['perfil'], {}).get('vaga.etapa') and not v)
    areas = [u['departamento']] if u and escopo_depto(u) else AREAS
    versao_ini = v.get('versao') if v else None
    d, card = novo_dialogo(holder, (t('Editar solicitação') if v else t('Registrar solicitação aprovada')), 560)
    e = v or {}
    area_ini = e.get('area') or (areas[0] if len(areas) == 1 else None)
    with card:
        if not v:
            ui.label(t('Registre aqui somente requisições já aprovadas no Approvals.')).classes('muted text-xs')
        tit = ui.input(t('Título da vaga *'), value=e.get('titulo', ''), validation=v_obrigatorio('Informe o título (mínimo 3 caracteres)', 3)).classes('w-full').props('outlined maxlength=120')
        with ui.row().classes('w-full no-wrap'):
            area = ui.select(com_atual(areas, e.get('area')), value=area_ini, label=t('Departamento *'), validation=v_obrigatorio('Escolha o departamento')).classes('flex-1').props('outlined')
            mot = ui.select({x: t(x) for x in com_atual(MOTIVOS, e.get('motivo'))}, value=e.get('motivo') or MOTIVOS[0], label=t('Motivo')).classes('flex-1').props('outlined')
            pos = ui.number(t('Posições'), value=e.get('posicoes', 1), min=1, max=50, format='%d').classes('w-24').props('outlined')
        sol_ini = e.get('solicitante_id') if v else (u['id'] if u and escopo_depto(u) else None)
        with ui.row().classes('w-full no-wrap'):
            sol_u = ui.select(opcoes_solicitante(area_ini, v), value=sol_ini,
                              label=t('Solicitante (usuário)')).classes('flex-1').props('outlined')
            sol = ui.input(t('Nome do solicitante *'), value=e.get('solicitante', '') or (u['nome'] if sol_ini and u else ''), validation=v_obrigatorio('Informe o solicitante (mínimo 3 caracteres)', 3)
                           ).classes('flex-1').props('outlined maxlength=120')
        def ao_mudar_area(ev):
            sol_u.set_options(opcoes_solicitante(ev.value), value=None)
        def ao_mudar_solic(ev):
            if ev.value and usuario(ev.value):
                sol.set_value(usuario(ev.value)['nome'])
        area.on_value_change(ao_mudar_area)
        sol_u.on_value_change(ao_mudar_solic)
        with ui.row().classes('w-full no-wrap'):
            resp = ui.select(opcoes_responsavel(v), value=e.get('responsavel_id'),
                             label=t('Responsável RH') + (' *' if define_resp else t(' (definido pelo RH)')),
                               validation=(v_obrigatorio('Escolha o Responsável RH') if define_resp else None)).classes('flex-1').props('outlined')
            if not define_resp:
                resp.props('disable')
            loc = ui.input(t('Local'), value=e.get('local', 'São Paulo - SP')).classes('flex-1').props('outlined')
        with ui.row().classes('w-full no-wrap'):
            contr = ui.select({k: t(x) for k, x in TIPOS_CONTRATO.items()}, value=e.get('tipo_contrato') or 'clt', label=t('Tipo de contrato')).classes('flex-1').props('outlined')
            prio = ui.select({k: t(x) for k, x in PRIORIDADES.items()}, value=e.get('prioridade') or 'normal', label=t('Prioridade')).classes('flex-1').props('outlined')
            prz = ui.input(t('Prazo desejado'), value=e['prazo'].isoformat() if e.get('prazo') else '').classes('flex-1').props('outlined type=date')
        with ui.row().classes('w-full no-wrap'):
            smin = ui.number(t('Salário mínimo (R$)'), value=e.get('salario_min'), min=0, format='%.2f').classes('flex-1').props('outlined')
            smax = ui.number(t('Salário máximo (R$)'), value=e.get('salario_max'), min=0, format='%.2f',
                validation=lambda x: 'O máximo não pode ser menor que o mínimo' if (x is not None and smin.value is not None and x < smin.value) else None).classes('flex-1').props('outlined')
            smin.on_value_change(lambda _: smax.validate())
        desc = ui.textarea(t('Descrição / requisitos'), value=e.get('descricao', '')).classes('w-full').props('outlined autogrow')
    def salvar():
        titulo_txt = (tit.value or '').strip()
        nome_sol = (sol.value or '').strip()
        if not validar_campos(tit, area, sol, resp, smax):
            aviso_campos()
            return
        if area.value not in areas and not (v and area.value == v['area']):
            ui.notify(t('Você só pode registrar vagas do seu departamento.'), type='warning')
            return
        sal_min = float(smin.value) if smin.value not in (None, '') else None
        sal_max = float(smax.value) if smax.value not in (None, '') else None
        if sal_min is not None and sal_max is not None and sal_min > sal_max:
            ui.notify(t('O salário mínimo não pode ser maior que o máximo.'), type='warning')
            return
        try:
            prazo = date.fromisoformat(prz.value) if prz.value else None
        except ValueError:
            ui.notify(t('Informe um prazo válido.'), type='warning')
            return
        if v and desatualizado(v, VAGAS, versao_ini):
            d.close()
            depois(v['id'] if v in VAGAS else None)
            return
        if define_resp:
            rid = resp.value
            rnome = (usuario(rid) or {}).get('nome') or (v['responsavel'] if v else '')
        else:
            rid, rnome = (v.get('responsavel_id'), v['responsavel']) if v else (None, '')
        dados = dict(titulo=titulo_txt, area=area.value, solicitante=nome_sol, solicitante_id=sol_u.value,
                     motivo=mot.value, posicoes=int(pos.value or 1), responsavel=rnome, responsavel_id=rid,
                     local=(loc.value or '').strip() or 'São Paulo - SP', descricao=desc.value or '',
                     tipo_contrato=contr.value, prioridade=prio.value or 'normal', prazo=prazo,
                     salario_min=sal_min, salario_max=sal_max)
        if v:
            v.update(dados)
            if dados['descricao'].strip():
                v['checklist'][1] = True
            if v['etapa'] == E_PROPOSTA:
                sincronizar_pendentes(v)  # responsável/depto. podem ter mudado
            if not gravar('vaga', v):
                d.close()
                depois(v['id'] if v in VAGAS else None)
                return
            log(f'Solicitação editada: {titulo_txt}', v['id'])
            ui.notify(t('Solicitação atualizada.'), type='positive')
            alvo = v['id']
        else:
            nv = dict(id=None, solicitacao=hoje(), etapa=E_RECEBIDA, inicio=None, publicada=None, conclusao=None,
                      versao=1, situacao=SIT_ATIVA, motivo_situacao='', data_etapa=hoje(),
                      checklist=[True, False, False, False, False], aprovacoes=[], **dados)
            if dados['descricao'].strip():
                nv['checklist'][1] = True
            if not gravar('vaga', nv):
                return  # formulário fica aberto para nova tentativa
            VAGAS.append(nv)
            log(f'Solicitação registrada: {titulo_txt} • {area.value}', nv['id'])
            ui.notify(t('Solicitação {codigo} registrada.', codigo=codigo(nv)), type='positive')
            alvo = nv['id']
        d.close()
        depois(alvo)
    botoes(d, card, (t('Salvar') if v else t('Registrar solicitação')), salvar)
    d.open()
def dlg_situacao(holder, v, nova, depois):
    """Colocar em espera, cancelar ou reativar a vaga (com motivo)."""
    if negar('vaga.etapa', v):
        return
    if concluida(v):
        ui.notify(t('Vaga concluída: a situação não pode ser alterada.'), type='warning')
        return
    titulos = {SIT_ESPERA: 'Colocar vaga em espera', SIT_CANCELADA: 'Cancelar vaga', SIT_ATIVA: 'Reativar vaga'}
    sit_ini = sit(v)
    d, card = novo_dialogo(holder, f"{t(titulos[nova])} — {v['titulo']}", 500)
    with card:
        if nova == SIT_CANCELADA:
            ui.label(t('A vaga sai do painel de recrutamento e dos indicadores ativos. '
                     'Os candidatos e o histórico são mantidos; você pode reativá-la depois.')).classes('text-[13px]')
        elif nova == SIT_ESPERA:
            ui.label(t('A vaga continua visível, mas não pode avançar de etapa até ser reativada.')).classes('text-[13px]')
        else:
            ui.label(t('A vaga volta ao processo na etapa “{v}”.', v=t(ETAPAS[v['etapa'] - 1]))).classes('text-[13px]')
        mot = ui.input(t('Motivo') + (' *' if nova != SIT_ATIVA else t(' (opcional)')),
                         validation=(v_obrigatorio('Informe o motivo (mínimo 3 caracteres)', 3) if nova != SIT_ATIVA else None),
                       placeholder=t('Ex.: orçamento congelado, posição suspensa pelo gestor...')).classes('w-full').props('outlined maxlength=255')
    def salvar():
        m = (mot.value or '').strip()
        if not validar_campos(mot):
            aviso_campos()
            return
        if v not in VAGAS or sit(v) != sit_ini:
            _avisar(t('A situação desta vaga mudou enquanto o formulário estava aberto. Nada foi alterado.'), 'warning')
            d.close()
            depois(v['id'] if v in VAGAS else None)
            return
        r = mudar_situacao(v, nova, m)
        d.close()
        if r:
            ui.notify(f"{v['titulo']}: {t(SITUACOES[nova])}.", type='positive')
        depois(v['id'] if v in VAGAS else None)
    botoes(d, card, titulos[nova].split(' ')[0], salvar)
    d.open()
def itens_situacao(holder, v, depois):
    """Itens de menu para mudar a situação da vaga (usados em vários menus)."""
    if concluida(v) or not pode('vaga.etapa', v):
        return
    if sit(v) != SIT_ATIVA:
        ui.menu_item(t('Reativar vaga'), lambda v=v: dlg_situacao(holder, v, SIT_ATIVA, depois))
    if sit(v) != SIT_ESPERA:
        ui.menu_item(t('Colocar em espera'), lambda v=v: dlg_situacao(holder, v, SIT_ESPERA, depois))
    if sit(v) != SIT_CANCELADA:
        ui.menu_item(t('Cancelar vaga'), lambda v=v: dlg_situacao(holder, v, SIT_CANCELADA, depois))
def dlg_encerrar_cand(holder, c, status, depois):
    """Reprovar candidato ou registrar desistência."""
    if negar('cand.gerenciar', vaga(c['vaga_id'])):
        return
    futuras = [e for e in ENTREVISTAS if e['cand_id'] == c['id'] and e['data'] >= hoje()]
    d, card = novo_dialogo(holder, (t('Reprovar {nome}', nome=c['nome']) if status == ST_REPROVADO else t('Registrar desistência de {nome}', nome=c['nome'])), 500)
    with card:
        ui.label(t('O candidato sai do quadro, mas continua no histórico e na lista de candidatos (filtro “Encerrados”). '
                 'Você pode reativá-lo depois.')).classes('text-[13px]')
        mot = ui.input(t('Motivo *'), placeholder=t('Ex.: perfil técnico, pretensão salarial, aceitou outra proposta...'),
                         validation=v_obrigatorio('Informe o motivo (mínimo 3 caracteres)', 3)
                       ).classes('w-full').props('outlined maxlength=255')
        canc = ui.checkbox(t('Cancelar {n_futuras} entrevista(s) futura(s)', n_futuras=len(futuras)), value=True).props('color=indigo-7') if futuras else None
    def salvar():
        m = (mot.value or '').strip()
        if not validar_campos(mot):
            aviso_campos()
            return
        if c not in CANDIDATOS or not cand_ativo(c):
            _avisar(t('Este candidato foi alterado por outra pessoa. Nada foi gravado.'), 'warning')
            d.close()
            depois()
            return
        r = encerrar_cand(c, status, m, bool(canc and canc.value))
        d.close()
        if r:
            ui.notify(f"{c['nome']}: {STATUS_CAND[status].lower()}.", type='positive')
        depois()
    botoes(d, card, (t('Reprovar') if status == ST_REPROVADO else t('Registrar desistência')), salvar)
    d.open()
def reativar_cand_ui(c, depois):
    if negar('cand.gerenciar', vaga(c['vaga_id'])):
        return
    v = vaga(c['vaga_id'])
    if v and not em_andamento(v):
        ui.notify(t('A vaga deste candidato está concluída ou cancelada. Reative a vaga antes.'), type='warning')
        return
    if reativar_cand(c):
        ui.notify(t('{nome} reativado(a) em “{v}”.', nome=c['nome'], v=t(COLUNAS[c['col']][0])), type='positive')
    depois()
def secao_indicacao(p=None):
    """v0.30: seção "Indicação de colaborador MCB" (cadastro e edição do candidato).

    Retorna dict com validar() -> bool e dados() -> dict com os campos indicado/indicacao_*.
    Os campos só aparecem (e só são validados) quando a resposta for Sim.
    """
    p = p or {}
    deptos = {dp['codigo']: (dp['codigo'] if dp['nome'] == dp['codigo'] else f"{dp['codigo']} — {dp['nome']}")
              for dp in DEPTOS if dp['ativo']}
    atual = p.get('indicacao_depto') or None
    if atual and atual not in deptos:  # departamento desativado: mantém o valor atual no select
        deptos[atual] = f'{atual} (inativo)'
    ui.separator().classes('my-1')
    with ui.row().classes('w-full items-center justify-between no-wrap'):
        ui.label(t('Indicação de colaborador MCB')).classes('font-bold text-[14px]')
        ind = ui.toggle({False: t('Não'), True: t('Sim')}, value=bool(p.get('indicado'))).props('no-caps dense unelevated toggle-color=indigo-7')
    with ui.column().classes('w-full gap-2') as bloco:
        nome = ui.input(t('Nome do colaborador *'), value=p.get('indicacao_nome') or '',
                        validation=lambda v: None if not ind.value or len((v or '').strip()) >= 3
                        else t('Informe o nome do colaborador (mínimo 3 caracteres)')).classes('w-full').props('outlined maxlength=120')
        with ui.row().classes('w-full no-wrap'):
            email = ui.input(t('E-mail do colaborador'), value=p.get('indicacao_email') or '',
                             validation=v_email()).classes('flex-1').props('outlined maxlength=160')
            depto_sel = ui.select(deptos, value=atual, label=t('Departamento'), clearable=True).classes('w-56').props('outlined')
        notas = ui.textarea(t('Notas'), value=p.get('indicacao_notas') or '').classes('w-full').props('outlined autogrow maxlength=2000')
    bloco.bind_visibility_from(ind, 'value')

    def validar():
        return True if not ind.value else validar_campos(nome, email)

    def dados():
        if not ind.value:
            return dict(indicado=False, indicacao_nome='', indicacao_email='', indicacao_depto='', indicacao_notas='')
        return dict(indicado=True, indicacao_nome=(nome.value or '').strip(), indicacao_email=(email.value or '').strip().lower(),
                    indicacao_depto=depto_sel.value or '', indicacao_notas=(notas.value or '').strip())
    return dict(validar=validar, dados=dados)
def dlg_candidato(holder, depois, vaga_id=None):
    """Cadastra uma pessoa nova (cadastro único) e, se escolhida, já cria a candidatura na vaga."""
    if negar('cand.gerenciar'):
        return
    u = sessao()
    abertas = [v for v in VG() if v['etapa'] in RECRUTAMENTO and ativa(v) and pode('cand.gerenciar', v)]
    sem_vaga_ok = not (u and escopo_depto(u))  # perfis por departamento sempre ligam a pessoa a uma vaga
    if not abertas and not sem_vaga_ok:
        ui.notify(t('Não há vagas ativas em recrutamento que você possa alterar.'), type='warning')
        return
    opcoes = {None: t('— só banco de talentos (sem vaga) —')} if sem_vaga_ok else {}
    opcoes.update({v['id']: f"{v['titulo']} • {v['area']}" for v in abertas})
    ids = [v['id'] for v in abertas]
    d, card = novo_dialogo(holder, t('Novo candidato'), 560)
    with card:
        ui.label(t('Cada pessoa tem um cadastro único. Se o e-mail já existir, o cadastro atual é reaproveitado.')).classes('muted text-xs')
        nome = ui.input(t('Nome completo *'), validation=v_obrigatorio('Informe o nome completo (mínimo 3 caracteres)', 3)).classes('w-full').props('outlined maxlength=120')
        with ui.row().classes('w-full no-wrap'):
            email = ui.input(t('E-mail'), validation=v_email()).classes('flex-1').props('outlined maxlength=160')
            tel = ui.input(t('Telefone')).classes('w-44').props('outlined maxlength=40')
        linkedin = ui.input(t('LinkedIn (opcional)')).classes('w-full').props('outlined maxlength=255')
        tags = ui.input(t('Competências (separe por vírgula)'), placeholder=t('Ex.: Inglês, Excel')).classes('w-full').props('outlined')
        indic = secao_indicacao()
        ui.separator().classes('my-1')
        vg = ui.select(opcoes, value=vaga_id if vaga_id in ids else (None if sem_vaga_ok else ids[0]),
                       label=t('Vaga')).classes('w-full').props('outlined')
        col = ui.select({i: t(c[0]) for i, c in enumerate(COLUNAS)}, value=0, label=t('Etapa da candidatura')).classes('w-full').props('outlined')
        ui.label(t('Use apenas dados fictícios neste protótipo.')).classes('muted text-xs')
    def salvar():
        n = (nome.value or '').strip()
        m = (email.value or '').strip().lower()
        campos_ok = validar_campos(nome, email)
        if not (indic['validar']() and campos_ok):
            aviso_campos()
            return
        alvo = vaga(vg.value) if vg.value else None
        if vg.value and (not alvo or alvo['etapa'] not in RECRUTAMENTO or not ativa(alvo)):
            ui.notify(t('Esta vaga não está mais ativa em recrutamento. Feche e abra o formulário novamente.'), type='warning')
            return
        if alvo and negar('cand.gerenciar', alvo):
            return
        existente = pessoa_por_email(m)
        lista_tags = [x.strip() for x in (tags.value or '').split(',') if x.strip()]
        p = existente or dict(id=None, nome=n, email=m, telefone=(tel.value or '').strip(),
                              linkedin=(linkedin.value or '').strip(), tags=lista_tags, resumo='', criado_em=hoje(), versao=1,
                              **indic['dados']())
        if existente and indic['dados']()['indicado']:
            ui.notify(t('Cadastro existente reaproveitado: a indicação não foi alterada. Use “Editar dados” na ficha do candidato.'),
                      type='info')
        if not alvo:
            if existente:
                email.error = f"Já existe um cadastro com este e-mail: {existente['nome']}."
                return
            if _tentar(db.salvar_pessoa, p) is None:
                return
            PESSOAS.append(p)
            PESSOAS.sort(key=lambda x: x['nome'].lower())
            log(f'Candidato cadastrado no banco de talentos: {n}' + (' (indicação de colaborador MCB)' if p.get('indicado') else ''))
            d.close()
            ui.notify(t('{n} cadastrado(a) no banco de talentos.', n=n), type='positive')
            depois()
            return
        if existente and any(c['vaga_id'] == alvo['id'] for c in candidaturas_de(existente['id'])):
            ui.notify(t('{nome} já participa desta vaga.', nome=existente['nome']), type='warning')
            return
        nova_p = not p.get('id')
        c = dict(id=None, pessoa_id=p.get('id'), nome=p['nome'], email=p['email'], vaga_id=alvo['id'], col=col.value,
                 data=hoje(), tags=list(p['tags']), status=ST_ATIVO, motivo_saida='')
        if _tentar(db.nova_candidatura, p, c) is None:
            return
        if nova_p:
            PESSOAS.append(p)
            PESSOAS.sort(key=lambda x: x['nome'].lower())
        CANDIDATOS.append(c)
        log(f"Candidato adicionado: {p['nome']} em {alvo['titulo']}" + (' (cadastro existente)' if existente else '')
            + (' (indicação de colaborador MCB)' if nova_p and p.get('indicado') else ''), alvo['id'])
        d.close()
        ui.notify(t('{nome} incluído(a) em {titulo}', nome=p['nome'], titulo=alvo['titulo']) + (t(' — cadastro existente reaproveitado') if existente else '') + '.',
                  type='positive')
        depois(alvo['id'])
    botoes(d, card, t('Cadastrar'), salvar)
    d.open()
def dlg_selecionar_cand(holder, depois, vaga_id=None, pessoa_id=None):
    """Inclui na vaga pessoas do cadastro único. Cada uma ganha uma candidatura nova em "Inscritos"."""
    if negar('cand.gerenciar'):
        return
    abertas = [v for v in VG() if v['etapa'] in RECRUTAMENTO and ativa(v) and pode('cand.gerenciar', v)]
    if pessoa_id:  # aberto pela ficha: só vagas em que a pessoa ainda não está
        ja_vagas = {c['vaga_id'] for c in candidaturas_de(pessoa_id)}
        abertas = [v for v in abertas if v['id'] not in ja_vagas]
    if not abertas:
        ui.notify(t('Não há vagas ativas em recrutamento disponíveis para incluir.'), type='warning')
        return
    ids = [v['id'] for v in abertas]
    st = dict(vaga=vaga_id if vaga_id in ids else ids[0], busca='', depto='Todos', status='Todos',
              sel={pessoa_id} if pessoa_id else set())
    d, card = novo_dialogo(holder, t('Incluir candidatos do cadastro'), 860)
    with card:
        ui.label(t('Escolha pessoas do cadastro único. Cada uma ganha uma candidatura nova nesta vaga, em “Inscritos”; '
                 'as outras candidaturas dela não mudam.')).classes('muted text-xs')
        def trocar_vaga(e):
            st['vaga'] = e.value
            lista.refresh()
        ui.select({v['id']: f"{v['titulo']} • {v['area']} • {codigo(v)}" for v in abertas}, value=st['vaga'],
                  label=t('Vaga de destino *'), on_change=trocar_vaga).classes('w-full').props('outlined')
        with ui.row().classes('w-full no-wrap gap-2 items-center'):
            busca = ui.input(placeholder=t('Buscar por nome, e-mail ou competência'),
                             on_change=lambda e: (st.update(busca=(e.value or '').strip().lower()), lista.refresh())
                             ).props('outlined dense clearable debounce=250').classes('flex-1')
            with busca.add_slot('prepend'):
                ui.icon('search')
            ui.select({'Todos': t('Todos'), **{x: x for x in AREAS}}, value='Todos', label=t('Depto. da última vaga'),
                      on_change=lambda e: (st.update(depto=e.value), lista.refresh())).props('outlined dense').classes('w-44')
            ui.select({x: t(x) for x in ('Todos', 'Em processo ativo', 'Sem processo ativo')}, value='Todos', label=t('Situação'),
                      on_change=lambda e: (st.update(status=e.value), lista.refresh())).props('outlined dense').classes('w-44')
        with ui.row().classes('w-full items-center'):
            cont = ui.label('').classes('text-[13px] font-semibold')
            ui.space()
            ui.button(t('Cadastrar pessoa nova'), icon='person_add',
                      on_click=lambda: (d.close(), dlg_candidato(holder, depois, st['vaga']))).props('flat dense no-caps color=indigo-7')
        def contar():
            cont.set_text(f"{len(st['sel'])} selecionado(s)")
        def marcar(pid, valor):
            if valor:
                st['sel'].add(pid)
            else:
                st['sel'].discard(pid)
            contar()
        @ui.refreshable
        def lista():
            ja = {c['pessoa_id'] for c in cands_da_vaga(st['vaga'])}
            st['sel'].difference_update(ja)
            contar()
            busca = st['busca']
            itens = []
            for p in PS():
                if p['id'] in ja:
                    continue
                ult = ultima_candidatura(p)
                vo = vaga(ult['vaga_id']) if ult else None
                if st['depto'] != 'Todos' and (not vo or vo['area'] != st['depto']):
                    continue
                em_proc = any(cand_ativo(c) and vaga(c['vaga_id']) and em_andamento(vaga(c['vaga_id']))
                              for c in candidaturas_de(p['id']))
                if (st['status'] == 'Em processo ativo' and not em_proc) or (st['status'] == 'Sem processo ativo' and em_proc):
                    continue
                if busca and busca not in f"{p['nome']} {p['email']} {' '.join(p['tags'])}".lower():
                    continue
                itens.append((p, ult, vo))
            itens.sort(key=lambda x: x[0]['nome'].lower())
            if not itens:
                vazio(t('Nenhuma pessoa do cadastro disponível para estes filtros.'))
                return
            with ui.column().classes('w-full gap-1 max-h-[45vh] overflow-y-auto'):
                for p, ult, vo in itens[:300]:
                    with ui.row().classes('w-full items-center no-wrap gap-2 px-2 py-1 rounded').style('border:1px solid #eef0f7'):
                        ui.checkbox(value=p['id'] in st['sel'], on_change=lambda e, pid=p['id']: marcar(pid, e.value)).props('color=indigo-7 dense')
                        avatar(p['nome'])
                        with ui.column().classes('gap-0 flex-1 min-w-0'):
                            ui.label(p['nome']).classes('font-semibold text-[13px]')
                            ui.label(email_pessoa(p)).classes('muted text-[11px]')
                        with ui.column().classes('gap-0 items-end min-w-0').style('max-width:300px'):
                            if vo:
                                ui.label(t('Última: {titulo} • {area}', titulo=vo['titulo'], area=vo['area'])).classes('text-[12px] text-right')
                                ui.label(t('{v} • {fmt} • {n_candidaturas_de} candidatura(s)', v=t(COLUNAS[ult['col']][0]), fmt=fmt(ult['data']), n_candidaturas_de=len(candidaturas_de(p['id'])))).classes('muted text-[11px]')
                            else:
                                ui.label(t('Banco de talentos — sem candidatura')).classes('muted text-[12px]')
                        if ult:
                            status_pill_cand(ult)
            if len(itens) > 300:
                ui.label(t('Mostrando 300 pessoas. Refine a busca para ver as demais.')).classes('muted text-xs')
        lista()
    def salvar():
        alvo = vaga(st['vaga'])
        if not alvo or alvo['etapa'] not in RECRUTAMENTO or not ativa(alvo):
            ui.notify(t('Esta vaga não está mais ativa em recrutamento. Feche e abra o formulário novamente.'), type='warning')
            return
        if negar('cand.gerenciar', alvo):
            return
        if not st['sel']:
            ui.notify(t('Selecione pelo menos um candidato.'), type='warning')
            return
        feitos, falhas = [], 0
        for pid in sorted(st['sel']):
            p = pessoa(pid)
            if not p or any(c['vaga_id'] == alvo['id'] for c in candidaturas_de(pid)):
                continue
            c = dict(id=None, pessoa_id=pid, nome=p['nome'], email=p['email'], vaga_id=alvo['id'], col=0,
                     data=hoje(), tags=list(p['tags']), status=ST_ATIVO, motivo_saida='')
            try:
                db.nova_candidatura(p, c)
            except Exception as erro:  # noqa: BLE001
                print('Erro ao incluir candidatura:', erro)
                falhas += 1
                continue
            CANDIDATOS.append(c)
            feitos.append(p['nome'])
            log(f"Candidato incluído a partir do cadastro: {p['nome']} em {alvo['titulo']}", alvo['id'])
        d.close()
        if feitos:
            ui.notify(t('{n_feitos} candidato(s) incluído(s) em {titulo}.', n_feitos=len(feitos), titulo=alvo['titulo']), type='positive')
        if falhas:
            ui.notify(t('{falhas} candidato(s) não foram gravados. Tente novamente.', falhas=falhas), type='warning')
        depois(alvo['id'])
    botoes(d, card, t('Incluir na vaga'), salvar)
    d.open()
 