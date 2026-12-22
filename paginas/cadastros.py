"""Usuários, cargos, departamentos e permissões.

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
# PÁGINA — Cadastros: usuários, cargos, departamentos e permissões
# =====================================================================
def atualizar_responsaveis():
    """Responsável RH = usuários ativos cujo perfil pode conduzir vagas (avançar etapa)."""
    RESP_USUARIOS[:] = sorted((u for u in USUARIOS if u['ativo'] and u['perfil'] != 'DEV'
                               and MATRIZ.get(u['perfil'], {}).get('vaga.etapa')), key=lambda u: u['nome'])
    RESPONSAVEIS[:] = [u['nome'] for u in RESP_USUARIOS]
def cargo_nome(cid):
    return next((c['nome'] for c in CARGOS if c['id'] == cid), '—')
def cargo_por_id(cid):
    return next((c for c in CARGOS if c['id'] == cid), None)
def sou_dev():
    u = sessao()
    return bool(u and u['perfil'] == 'DEV')
def protegido(alvo):
    """Somente um Developer altera outro Developer."""
    if alvo.get('perfil') == 'DEV' and not sou_dev():
        ui.notify(t('Usuário Developer (master): somente outro Developer pode alterá-lo.'), type='warning')
        return True
    return False
def perfis_visiveis():
    return {p['codigo']: p['nome'] for p in PERFIS_DB if p['codigo'] != 'DEV' or sou_dev()}
def admins_ativos():
    return [x for x in USUARIOS if x['perfil'] in ('ADMIN', 'DEV') and x['ativo']]
def _tentar(funcao, *args, **kw):
    try:
        r = funcao(*args, **kw)
        return True if r is None else r
    except Exception as erro:  # noqa: BLE001
        ui.notify(db.mensagem_erro(erro), type='negative', multi_line=True)
        return None
EMAIL_OK = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
CODIGO_OK = re.compile(r'^[A-Z0-9&/_-]{2,20}$')
def senha_fraca(senha):
    if len(senha or '') < 8:
        return t('A senha deve ter pelo menos 8 caracteres.')
    if not re.search(r'[A-Za-z]', senha) or not re.search(r'\d', senha):
        return t('A senha deve ter letras e números.')
    return None
def dlg_usuario(holder, depois, u=None):
    if negar('admin.cadastros'):
        return
    if u and protegido(u):
        return
    ativos = [c for c in CARGOS if (c['ativo'] or (u and c['id'] == u['cargo_id']))
              and (sou_dev() or c.get('perfil_padrao') != 'DEV')]
    if not ativos:
        ui.notify(t('Cadastre um cargo antes de cadastrar usuários.'), type='warning')
        return
    e = u or {}
    eu = sessao()
    d, card = novo_dialogo(holder, (t('Editar usuário') if u else t('Novo usuário')), 560)
    with card:
        nome = ui.input(t('Nome completo *'), value=e.get('nome', '')).classes('w-full').props('outlined maxlength=120')
        email = ui.input(t('E-mail corporativo (login) *'), value=e.get('email', '')).classes('w-full').props('outlined maxlength=160')
        with ui.row().classes('w-full no-wrap'):
            cargo = ui.select({c['id']: c['nome'] for c in ativos}, value=e.get('cargo_id', ativos[0]['id']),
                              label=t('Cargo *')).classes('flex-1').props('outlined')
            depto_sel = ui.select({None: '—', **{a: a for a in com_atual(AREAS, e.get('departamento'))}},
                                  value=e.get('departamento'), label=t('Departamento')).classes('flex-1').props('outlined')
        perfil_ini = e.get('perfil') or (cargo_por_id(cargo.value) or {}).get('perfil_padrao') or 'CONSULTA'
        perfil = ui.select(perfis_visiveis(), value=perfil_ini,
                           label=t('Perfil de acesso *')).classes('w-full').props('outlined')
        ajuda = ui.label('').classes('muted text-xs')
        def explicar():
            info = perfil_info(perfil.value)
            ajuda.set_text(t(info['descricao']) + (t(' • exige departamento') if info['escopo'] == 'departamento' else ''))
        def ao_trocar_cargo(ev):
            padrao = (cargo_por_id(ev.value) or {}).get('perfil_padrao')
            if padrao:
                perfil.set_value(padrao)
                ui.notify(t('Perfil ajustado para o padrão do cargo: {nome}.', nome=perfil_info(padrao)['nome']))
        explicar()
        perfil.on_value_change(lambda _: explicar())
        cargo.on_value_change(ao_trocar_cargo)
        ui.separator().classes('my-1')
        ui.label(t('Senha provisória') + (t(' (deixe em branco para manter a atual)') if u else '')).classes('text-[13px] font-semibold')
        senha = ui.input(t('Senha provisória'), password=True, password_toggle_button=True).classes('w-full').props('outlined')
        ui.label(t('Mínimo 8 caracteres, com letras e números. O usuário troca a senha no primeiro acesso.')).classes('muted text-xs')
        ativo = ui.switch(t('Ativo'), value=e.get('ativo', True)).props('color=indigo-7')
    def salvar():
        if negar('admin.cadastros'):
            return
        n, m = (nome.value or '').strip(), (email.value or '').strip().lower()
        if len(n) < 3:
            ui.notify(t('Informe o nome completo.'), type='warning')
            return
        if not EMAIL_OK.match(m):
            ui.notify(t('Informe um e-mail válido.'), type='warning')
            return
        if any(x['email'] == m and x['id'] != e.get('id') for x in USUARIOS):
            ui.notify(t('Já existe um usuário com esse e-mail.'), type='warning')
            return
        if perfil_info(perfil.value)['escopo'] == 'departamento' and not depto_sel.value:
            ui.notify(t('O perfil {nome} exige um departamento.', nome=perfil_info(perfil.value)['nome']), type='warning')
            return
        nova = (senha.value or '').strip()
        if nova and (erro := senha_fraca(nova)):
            ui.notify(erro, type='warning')
            return
        dados = dict(nome=n, email=m, cargo_id=cargo.value, departamento=depto_sel.value, perfil=perfil.value, ativo=bool(ativo.value))
        if dados['perfil'] == 'DEV' and not sou_dev():
            ui.notify(t('Somente um Developer pode atribuir o perfil Developer.'), type='warning')
            return
        if u and u['perfil'] == 'ADMIN' and u['ativo'] and len(admins_ativos()) == 1 \
                and (dados['perfil'] != 'ADMIN' or not dados['ativo']):
            ui.notify(t('Este é o único administrador ativo. Cadastre outro antes de alterá-lo.'), type='warning')
            return
        if u and eu and u['id'] == eu['id'] and not dados['ativo']:
            ui.notify(t('Você não pode desativar o próprio usuário.'), type='warning')
            return
        trocar = bool(nova) and not (u and eu and u['id'] == eu['id'])
        rid = _tentar(db.salvar_usuario, dict(e, **dados), senha=nova or None, trocar_senha=trocar)
        if rid is None:
            return
        nome_antigo = u['nome'] if u else None
        if u:
            u.update(dados)
            if nova:
                u.update(tem_senha=True, trocar_senha=trocar)
            if nome_antigo != n:  # vagas vinculadas pelo id passam a mostrar o novo nome
                if _tentar(db.renomear_usuario_nas_vagas, u['id'], n) is None:
                    ui.notify(t('O usuário foi salvo, mas as vagas dele mantiveram o nome antigo.'), type='warning')
                else:
                    for v in VAGAS:
                        if v.get('responsavel_id') == u['id']:
                            v['responsavel'] = n
                            v['versao'] = v.get('versao', 1) + 1
                        if v.get('solicitante_id') == u['id']:
                            v['solicitante'] = n
                            v['versao'] = v.get('versao', 1) + 1
            log(f'Usuário editado: {n}' + (' (senha redefinida)' if nova else ''))
        else:
            USUARIOS.append(dict(id=rid, tem_senha=bool(nova), trocar_senha=trocar, ultimo_acesso=None, **dados))
            USUARIOS.sort(key=lambda x: x['nome'])
            log(f"Usuário cadastrado: {n} ({cargo_nome(cargo.value)} • {perfil_info(perfil.value)['nome']})")
        atualizar_responsaveis()
        d.close()
        ui.notify(t('Usuário salvo.') + ('' if nova or (u and u.get('tem_senha')) else t(' Ele só poderá entrar após receber uma senha.')),
                  type='positive')
        depois()
    botoes(d, card, (t('Salvar') if u else t('Cadastrar')), salvar)
    d.open()
def dlg_cargo(holder, depois, c=None):
    if negar('admin.cadastros'):
        return
    if c and c.get('perfil_padrao') == 'DEV' and not sou_dev():
        ui.notify(t('O cargo Developer só pode ser alterado por um Developer.'), type='warning')
        return
    e = c or {}
    d, card = novo_dialogo(holder, (t('Editar cargo') if c else t('Novo cargo')), 480)
    with card:
        nome = ui.input(t('Nome do cargo *'), value=e.get('nome', '')).classes('w-full').props('outlined maxlength=80')
        desc = ui.input(t('Descrição'), value=e.get('descricao', '')).classes('w-full').props('outlined maxlength=255')
        perfil = ui.select(perfis_visiveis(), value=e.get('perfil_padrao'),
                           label=t('Perfil de acesso padrão *')).classes('w-full').props('outlined')
        ui.label(t('Sugerido ao cadastrar usuários com este cargo. Não altera usuários já cadastrados.')).classes('muted text-xs')
        ativo = ui.switch(t('Ativo'), value=e.get('ativo', True)).props('color=indigo-7')
    def salvar():
        if negar('admin.cadastros'):
            return
        n = (nome.value or '').strip()
        if len(n) < 2 or not perfil.value:
            ui.notify(t('Informe o nome do cargo e o perfil padrão.'), type='warning')
            return
        if any(x['nome'].lower() == n.lower() and x['id'] != e.get('id') for x in CARGOS):
            ui.notify(t('Já existe um cargo com esse nome.'), type='warning')
            return
        dados = dict(nome=n, descricao=(desc.value or '').strip(), perfil_padrao=perfil.value, ativo=bool(ativo.value))
        if dados['perfil_padrao'] == 'DEV' and not sou_dev():
            ui.notify(t('Somente um Developer pode usar o perfil Developer.'), type='warning')
            return
        rid = _tentar(db.salvar_cargo, dict(e, **dados))
        if rid is None:
            return
        if c:
            c.update(dados)
            log(f'Cargo editado: {n}')
        else:
            CARGOS.append(dict(id=rid, **dados))
            log(f'Cargo cadastrado: {n}')
        CARGOS.sort(key=lambda x: x['nome'])
        d.close()
        ui.notify(t('Cargo salvo.'), type='positive')
        depois()
    botoes(d, card, (t('Salvar') if c else t('Cadastrar')), salvar)
    d.open()
def dlg_departamento(holder, depois, dp=None):
    if negar('admin.cadastros'):
        return
    e = dp or {}
    d, card = novo_dialogo(holder, (t('Editar departamento {codigo}', codigo=dp['codigo']) if dp else t('Novo departamento')), 560)
    with card:
        with ui.row().classes('w-full no-wrap'):
            cod = ui.input(t('Código (sigla) *'), value=e.get('codigo', '')).classes('w-40').props('outlined maxlength=20')
            if dp:
                cod.props('disable')
            nome = ui.input(t('Nome *'), value=e.get('nome', '')).classes('flex-1').props('outlined maxlength=100')
        if dp:
            ui.label(t('O código não pode ser alterado porque identifica o departamento nas vagas.')).classes('muted text-xs')
        ui.label(t('Aprovadores da contratação (controle — a aprovação oficial é no Approvals)')).classes('text-[13px] font-semibold mt-2')
        with ui.row().classes('w-full no-wrap'):
            dir_n = ui.input(t('Diretor'), value=e.get('diretor', '')).classes('flex-1').props('outlined maxlength=120')
            dir_e = ui.input(t('E-mail do Diretor'), value=e.get('email_diretor', '')).classes('flex-1').props('outlined maxlength=160')
        with ui.row().classes('w-full no-wrap'):
            md_n = ui.input(t('MD'), value=e.get('md', '')).classes('flex-1').props('outlined maxlength=120')
            md_e = ui.input(t('E-mail do MD'), value=e.get('email_md', '')).classes('flex-1').props('outlined maxlength=160')
        ativo = ui.switch(t('Ativo'), value=e.get('ativo', True)).props('color=indigo-7')
    def salvar():
        if negar('admin.cadastros'):
            return
        c = (cod.value or '').strip().upper()
        n = (nome.value or '').strip()
        if not CODIGO_OK.match(c) or len(n) < 2:
            ui.notify(t('Informe código (2 a 20 caracteres: letras, números, & / - _) e nome.'), type='warning')
            return
        if not dp and depto(c):
            ui.notify(t('Já existe um departamento com esse código.'), type='warning')
            return
        for em in (dir_e.value, md_e.value):
            if (em or '').strip() and not EMAIL_OK.match(em.strip()):
                ui.notify(t('Confira os e-mails informados.'), type='warning')
                return
        dados = dict(codigo=c, nome=n, diretor=(dir_n.value or '').strip() or f'Diretor {c}',
                     email_diretor=(dir_e.value or '').strip().lower(), md=(md_n.value or '').strip() or f'MD {c}',
                     email_md=(md_e.value or '').strip().lower(), ativo=bool(ativo.value))
        if dp and dp['ativo'] and not dados['ativo']:
            em_uso = [v for v in VAGAS if v['area'] == c and em_andamento(v)]
            if em_uso:
                ui.notify(t('{n_em_uso} vaga(s) em andamento usam este departamento. Elas continuam normalmente, mas novas vagas não poderão usá-lo.', n_em_uso=len(em_uso)), type='info', multi_line=True)
        if _tentar(db.salvar_departamento, dados, novo=not dp) is None:
            return
        if dp:
            dp.update(dados)
        else:
            DEPTOS.append(dados)
            DEPTOS.sort(key=lambda x: x['codigo'])
        atualizar_areas()
        log(f"Departamento {'editado' if dp else 'cadastrado'}: {c}")
        d.close()
        ui.notify(t('Departamento salvo. Aprovações pendentes passam a mostrar os novos nomes.'), type='positive')
        depois()
    botoes(d, card, (t('Salvar') if dp else t('Cadastrar')), salvar)
    d.open()
def excluir_departamento_ui(holder, dp, depois):
    if negar('admin.cadastros'):
        return
    usos = sum(v['area'] == dp['codigo'] for v in VAGAS) + sum(u['departamento'] == dp['codigo'] for u in USUARIOS)
    if usos or dp['codigo'] == (PARAM.get('depto_rh') or 'HR&GA'):
        ui.notify(t('Departamento em uso (vagas, usuários ou departamento do RH). Desative em vez de excluir.'), type='warning')
        return
    def go():
        if _tentar(db.excluir_departamento, dp['codigo']) is None:
            return
        DEPTOS.remove(dp)
        atualizar_areas()
        log(f"Departamento excluído: {dp['codigo']}")
        depois()
    dlg_confirmar(holder, t('Excluir departamento'), t('Excluir o departamento {codigo}?', codigo=dp['codigo']), t('Excluir'), go)
def dlg_parametros(holder, depois):
    if negar('admin.cadastros'):
        return
    d, card = novo_dialogo(holder, t('Aprovadores gerais'), 520)
    with card:
        pn = ui.input(t('Presidente'), value=PARAM.get('presidente_nome') or 'Presidente').classes('w-full').props('outlined maxlength=120')
        pe = ui.input(t('E-mail do Presidente'), value=PARAM.get('presidente_email') or '').classes('w-full').props('outlined maxlength=160')
        rh = ui.select(com_atual(AREAS, PARAM.get('depto_rh')), value=PARAM.get('depto_rh') or None,
                       label=t('Departamento do RH (fornece “RH - Diretor” e “RH - MD”)')).classes('w-full').props('outlined')
    def salvar():
        email = (pe.value or '').strip().lower()
        if email and not EMAIL_OK.match(email):
            ui.notify(t('Confira o e-mail do Presidente.'), type='warning')
            return
        if not rh.value:
            ui.notify(t('Escolha o departamento do RH.'), type='warning')
            return
        valores = dict(presidente_nome=(pn.value or '').strip() or 'Presidente', presidente_email=email or None, depto_rh=rh.value)
        if _tentar(db.salvar_parametros, valores) is None:
            return
        PARAM.update(valores)
        log('Aprovadores gerais atualizados')
        d.close()
        ui.notify(t('Aprovadores gerais salvos.'), type='positive')
        depois()
    botoes(d, card, t('Salvar'), salvar)
    d.open()
def excluir_usuario_ui(holder, u, depois):
    if negar('admin.cadastros'):
        return
    if protegido(u):
        return
    eu = sessao()
    if eu and u['id'] == eu['id']:
        ui.notify(t('Você não pode excluir o próprio usuário.'), type='warning')
        return
    vagas_abertas = [v for v in VAGAS if e_responsavel(v, u) and em_andamento(v)]
    if vagas_abertas:
        ui.notify(t('{nome} é responsável por {n_vagas_abertas} vaga(s) em andamento. Troque o responsável dessas vagas ou desative o usuário.', nome=u['nome'], n_vagas_abertas=len(vagas_abertas)), type='warning', multi_line=True)
        return
    if u['perfil'] == 'ADMIN' and u['ativo'] and len(admins_ativos()) == 1:
        ui.notify(t('Não é possível excluir o único administrador ativo.'), type='warning')
        return
    def go():
        if _tentar(db.excluir_usuario, u['id']) is None:
            return
        USUARIOS.remove(u)
        for v in VAGAS:  # o MySQL zera o vínculo (ON DELETE SET NULL); o nome continua gravado
            if v.get('responsavel_id') == u['id']:
                v['responsavel_id'] = None
            if v.get('solicitante_id') == u['id']:
                v['solicitante_id'] = None
        atualizar_responsaveis()
        log(f"Usuário excluído: {u['nome']}")
        ui.notify(t('Usuário excluído.'))
        depois()
    dlg_confirmar(holder, t('Excluir usuário'), t('Excluir {nome} ({email})? Esta ação não pode ser desfeita.', nome=u['nome'], email=u['email']), t('Excluir'), go)
def excluir_cargo_ui(holder, c, depois):
    if negar('admin.cadastros'):
        return
    if c.get('perfil_padrao') == 'DEV' and not sou_dev():
        ui.notify(t('O cargo Developer só pode ser alterado por um Developer.'), type='warning')
        return
    em_uso = [u['nome'] for u in USUARIOS if u['cargo_id'] == c['id']]
    if em_uso:
        ui.notify(t('O cargo “{nome}” está em uso por {n_em_uso} usuário(s): {join}', nome=c['nome'], n_em_uso=len(em_uso), join=', '.join(em_uso[:3])) + ('…' if len(em_uso) > 3 else '') + t('. Troque o cargo deles ou desative o cargo.'), type='warning', multi_line=True)
        return
    def go():
        if _tentar(db.excluir_cargo, c['id']) is None:
            return
        CARGOS.remove(c)
        log(f"Cargo excluído: {c['nome']}")
        ui.notify(t('Cargo excluído.'))
        depois()
    dlg_confirmar(holder, t('Excluir cargo'), t('Excluir o cargo “{nome}”?', nome=c['nome']), t('Excluir'), go)
def alternar_ativo(registro, tipo, depois):
    if negar('admin.cadastros'):
        return
    if tipo == 'Usuário' and protegido(registro):
        return
    if tipo == 'Cargo' and registro.get('perfil_padrao') == 'DEV' and not sou_dev():
        ui.notify(t('O cargo Developer só pode ser alterado por um Developer.'), type='warning')
        return
    eu = sessao()
    if tipo == 'Usuário' and registro['ativo']:
        if eu and registro['id'] == eu['id']:
            ui.notify(t('Você não pode desativar o próprio usuário.'), type='warning')
            return
        if registro['perfil'] == 'ADMIN' and len(admins_ativos()) == 1:
            ui.notify(t('Não é possível desativar o único administrador ativo.'), type='warning')
            return
    registro['ativo'] = not registro['ativo']
    funcao = {'Usuário': db.salvar_usuario, 'Cargo': db.salvar_cargo, 'Departamento': db.salvar_departamento}[tipo]
    if _tentar(funcao, registro) is None:
        registro['ativo'] = not registro['ativo']
        return
    atualizar_responsaveis()
    atualizar_areas()
    nome = registro.get('nome') if tipo != 'Departamento' else registro['codigo']
    log(f"{tipo} {'ativado' if registro['ativo'] else 'desativado'}: {nome}")
    ui.notify(f"{nome} {'ativado' if registro['ativo'] else 'desativado'}.")
    depois()
def status_pill(ativo):
    ui.label((t('Ativo') if ativo else t('Inativo'))).classes('pill').style(
        'background:#e3f6ea;color:#1f9d55' if ativo else 'background:#eef0f7;color:#6b6a85')
PRESIDENCIA = '__PRESIDENCIA__'
def item_sub(icone, titulo, sub, n, on, ao_clicar, inativo=False):
    with ui.element('div').classes('nav-item' + (' nav-on' if on else '')).style(
            'height:auto;padding-top:6px;padding-bottom:6px' + (';opacity:.6' if inativo else '')).on('click', ao_clicar):
        ui.icon(icone).classes('nav-ic')
        with ui.column().classes('gap-0 flex-1 min-w-0'):
            ui.label(titulo).classes('nav-lbl font-semibold')
            ui.label((sub or '') + (t(' • inativo') if inativo else '')).classes('nav-lbl muted text-[11px]')
        if n:
            ui.label(str(n)).classes('sub-badge').tooltip(t('Vagas em andamento'))
def pessoa_card(papel, nome, email):
    with ui.row().classes('card p-3 items-center no-wrap gap-3 w-full'):
        avatar(nome or papel)
        with ui.column().classes('gap-0 min-w-0'):
            ui.label(papel).classes('muted text-[11px]')
            ui.label(nome or '—').classes('font-semibold text-[14px]')
            ui.label((email or t('sem e-mail'))).classes('muted text-xs')
def detalhe_presidencia(holder, atualizar):
    cod_rh = PARAM.get('depto_rh') or 'HR&GA'
    rh = depto(cod_rh) or {}
    with ui.element('div').classes('card p-4 w-full'):
        with ui.row().classes('w-full items-center no-wrap gap-3'):
            with ui.element('div').classes('icbox').style('background:#e3edfd'):
                ui.icon('account_balance').style(f'color:{COR_RECR}').classes('text-2xl')
            with ui.column().classes('gap-0 flex-1 min-w-0'):
                ui.label(t('Presidência')).classes('text-[20px] font-bold')
                ui.label(t('Última etapa do controle de aprovações da contratação.')).classes('muted text-[13px]')
            ui.button(t('Editar'), icon='edit', on_click=lambda: dlg_parametros(holder, atualizar)).props('no-caps outline color=indigo-7')
        with grade(None, 240).classes('mt-3'):
            pessoa_card(t('Presidente'), PARAM.get('presidente_nome') or t('Presidente'), PARAM.get('presidente_email'))
            pessoa_card(f'RH - Diretor ({cod_rh})', rh.get('diretor'), rh.get('email_diretor'))
            pessoa_card(f'RH - MD ({cod_rh})', rh.get('md'), rh.get('email_md'))
        ui.label(t('Departamento do RH: {cod_rh}. Ele fornece “RH - Diretor” e “RH - MD” para todas as vagas.', cod_rh=cod_rh)).classes('muted text-xs mt-2')
    with grade(None, 200):
        kpi('apartment', COR_RECR, '#fff', t('Departamentos ativos'), sum(1 for x in DEPTOS if x['ativo']),
            t('Escolha um no menu ao lado'), lambda: None)
        kpi('work_outline', COR_RECR, '#fff', t('Vagas em andamento'), sum(1 for v in VAGAS if em_andamento(v)), t('Ver visão geral'), '/')
        kpi('fact_check', COR_APROV, '#fff', t('Em aprovação da contratação'),
            sum(1 for v in VAGAS if v['etapa'] == E_PROPOSTA and em_andamento(v)), t('Ver aprovações'), '/aprovacoes')
def detalhe_departamento(holder, x, atualizar):
    if not x:
        vazio(t('Departamento não encontrado.'))
        return
    cod_rh = PARAM.get('depto_rh') or 'HR&GA'
    vagas_d = sorted((v for v in VAGAS if v['area'] == x['codigo'] and em_andamento(v)), key=lambda v: (v['etapa'], v['titulo']))
    usuarios_d = [u for u in USUARIOS if u['departamento'] == x['codigo'] and u['perfil'] != 'DEV']
    with ui.element('div').classes('card p-4 w-full'):
        with ui.row().classes('w-full items-center no-wrap gap-3'):
            with ui.element('div').classes('icbox').style('background:#e3edfd'):
                ui.icon(ICONES.get(x['codigo'], 'apartment')).style(f'color:{COR_RECR}').classes('text-2xl')
            with ui.column().classes('gap-0 flex-1 min-w-0'):
                with ui.row().classes('items-center gap-2'):
                    ui.label(x['codigo']).classes('text-[20px] font-bold')
                    status_pill(x['ativo'])
                    if x['codigo'] == cod_rh:
                        ui.label(t('Departamento do RH')).classes('pill').style('background:#e3edfd;color:#2f6fde')
                ui.label(x['nome']).classes('muted text-[13px]')
            ui.button(t('Editar'), icon='edit', on_click=lambda: dlg_departamento(holder, atualizar, x)).props('no-caps outline color=indigo-7')
            with ui.button(icon='more_horiz').props('flat dense round'):
                with ui.menu():
                    ui.menu_item((t('Desativar') if x['ativo'] else t('Ativar')), lambda: alternar_ativo(x, 'Departamento', atualizar))
                    ui.separator()
                    ui.menu_item(t('Excluir'), lambda: excluir_departamento_ui(holder, x, atualizar))
        with grade(None, 240).classes('mt-3'):
            pessoa_card('Diretor', x['diretor'], x['email_diretor'])
            pessoa_card('MD', x['md'], x['email_md'])
    with ui.element('div').classes('card p-4 w-full'):
        ui.label(t('Ordem do controle de aprovações da contratação')).classes('font-bold')
        ui.label(t('Vale para vagas deste departamento. A aprovação oficial acontece no Approvals.')).classes('muted text-xs')
        with grade(None, 190).classes('mt-2'):
            for i, (papel, pessoa) in enumerate(aprovadores(dict(area=x['codigo'], responsavel='')), 1):
                with ui.row().classes('items-start no-wrap gap-2'):
                    ui.label(str(i)).classes('num').style('background:#eef0f7;color:#1f1d3a;width:28px;height:28px;font-size:13px')
                    with ui.column().classes('gap-0 min-w-0'):
                        ui.label(papel).classes('font-semibold text-[13px]')
                        ui.label(pessoa).classes('muted text-xs')
    with ui.element('div').classes('card p-4 w-full'):
        ui.label(t('Vagas em andamento ({n_vagas_d})', n_vagas_d=len(vagas_d))).classes('font-bold')
        if not vagas_d:
            ui.label(t('Nenhuma vaga em andamento neste departamento.')).classes('muted text-[13px] mt-1')
        for v in vagas_d:
            with ui.row().classes('w-full items-center no-wrap gap-2 py-2 cursor-pointer row-hover').style(
                    'border-bottom:1px solid #f0f1f6').on('click', lambda v=v: ui.navigate.to(f"/?vaga_sel={v['id']}")):
                with ui.column().classes('gap-0 flex-1 min-w-0'):
                    ui.label(v['titulo']).classes('font-semibold text-[13px]')
                    ui.label(t('{codigo} • Responsável RH: {v}', codigo=codigo(v), v=(v['responsavel'] or t('A definir')))).classes('muted text-[11px]')
                pill(v['etapa'])
                sit_pill(v)
    with ui.element('div').classes('card p-4 w-full'):
        ui.label(t('Usuários do departamento ({n_usuarios_d})', n_usuarios_d=len(usuarios_d))).classes('font-bold')
        if not usuarios_d:
            ui.label(t('Nenhum usuário do portal neste departamento.')).classes('muted text-[13px] mt-1')
        for u in usuarios_d:
            with ui.row().classes('w-full items-center no-wrap gap-2 py-2').style('border-bottom:1px solid #f0f1f6'):
                avatar(u['nome'])
                with ui.column().classes('gap-0 flex-1 min-w-0'):
                    ui.label(u['nome']).classes('text-[13px] font-semibold')
                    ui.label(f"{cargo_nome(u['cargo_id'])} • {perfil_info(u['perfil'])['nome']}").classes('muted text-[11px]')
                status_pill(u['ativo'])
def painel_departamentos(holder, st, atualizar, filtro_status, termo):
    """Submenu: Presidência + um item por departamento; à direita, os dados do item escolhido."""
    lista = [x for x in DEPTOS if filtro_status(x)
             and (not termo or termo in f"{x['codigo']} {x['nome']} {x['diretor']} {x['md']}".lower())]
    sel = st.get('dsel') or PRESIDENCIA
    if sel != PRESIDENCIA and not any(x['codigo'] == sel for x in lista):
        sel = PRESIDENCIA
    st['dsel'] = sel
    def escolher(cod):
        st['dsel'] = cod
        atualizar()
    with ui.element('div').classes('w-full grid gap-4').style('grid-template-columns:250px minmax(0,1fr)'):
        with ui.column().classes('gap-0 w-full min-w-0').style('border-right:1px solid #eef0f7;padding-right:8px'):
            ui.label(t('PRESIDÊNCIA')).classes('nav-sec')
            item_sub('account_balance', t('Presidência'), PARAM.get('presidente_nome') or t('Presidente'), None,
                     sel == PRESIDENCIA, lambda: escolher(PRESIDENCIA))
            ui.label(t('DEPARTAMENTOS ({n_lista})', n_lista=len(lista))).classes('nav-sec')
            for x in lista:
                n = sum(1 for v in VAGAS if v['area'] == x['codigo'] and em_andamento(v))
                item_sub(ICONES.get(x['codigo'], 'apartment'), x['codigo'], x['nome'], n, sel == x['codigo'],
                         lambda c=x['codigo']: escolher(c), inativo=not x['ativo'])
            if not lista:
                ui.label(t('Nenhum departamento para os filtros.')).classes('muted text-xs px-3 py-2')
        with ui.column().classes('gap-4 w-full min-w-0'):
            if sel == PRESIDENCIA:
                detalhe_presidencia(holder, atualizar)
            else:
                detalhe_departamento(holder, depto(sel), atualizar)
@ui.page('/cadastros')
def pg_cadastros(aba: str = 'usuarios'):
    if (r := guarda('admin.cadastros')) is not None:
        return r
    holder = layout('cadastros')
    abas = ('usuarios', 'cargos', 'departamentos', 'permissoes')
    st = dict(aba=aba if aba in abas else 'usuarios', busca='', perfil='Todos', status='Ativos')
    rascunho = {}  # matriz em edição: {perfil: {perm: alcance}}
    def atualizar(_=None):
        corpo.refresh()
    def trocar(aba_nova):
        st.update(aba=aba_nova)
        rascunho.clear()
        corpo.refresh()
    def salvar_matriz():
        if negar('admin.cadastros'):
            return
        alterados = [p for p, m in rascunho.items() if p not in ('ADMIN', 'DEV') and m != MATRIZ.get(p, {})]
        if not alterados:
            ui.notify(t('Nenhuma alteração para salvar.'))
            return
        for p in alterados:
            if _tentar(db.salvar_permissoes_perfil, p, rascunho[p]) is None:
                return
            MATRIZ[p] = dict(rascunho[p])
            log(f"Permissões alteradas: {perfil_info(p)['nome']}")
        atualizar_responsaveis()
        ui.notify(t('Permissões salvas ({n_alterados} perfil(is)).', n_alterados=len(alterados)), type='positive')
        rascunho.clear()
        corpo.refresh()
    @ui.refreshable
    def corpo():
        aba_atual = st['aba']
        botao = {'usuarios': ('Novo usuário', lambda: dlg_usuario(holder, atualizar)),
                 'cargos': ('Novo cargo', lambda: dlg_cargo(holder, atualizar)),
                 'departamentos': ('Novo departamento', lambda: dlg_departamento(holder, atualizar)),
                 'permissoes': None}[aba_atual]
        titulo_secao(t('Cadastros'), t('Usuários, cargos, departamentos e o que cada perfil de acesso pode fazer.'), botao)
        with ui.row().classes('gap-2 items-center w-full'):
            for chave, rot in (('usuarios', t('Usuários ({n})', n=len(USUARIOS))), ('cargos', t('Cargos ({n})', n=len(CARGOS))),
                               ('departamentos', t('Departamentos ({n})', n=len(DEPTOS))), ('permissoes', t('Perfis e permissões'))):
                ui.button(rot, on_click=lambda k=chave: trocar(k)).props(
                    'no-caps rounded ' + ('unelevated color=indigo-7' if aba_atual == chave else 'outline color=indigo-7'))
            ui.space()
            if aba_atual == 'usuarios':
                ui.select({'Todos': t('Todos'), **{p['codigo']: p['nome'] for p in PERFIS_DB}}, value=st['perfil'], label=t('Perfil'),
                          on_change=lambda e: (st.update(perfil=e.value), corpo.refresh())).props('outlined dense').classes('w-52 bg-white')
            if aba_atual != 'permissoes':
                ui.select({x: t(x) for x in ('Todos', 'Ativos', 'Inativos')}, value=st['status'], label=t('Status'),
                          on_change=lambda e: (st.update(status=e.value), corpo.refresh())).props('outlined dense').classes('w-32 bg-white')
        filtro_status = lambda r: st['status'] == 'Todos' or r['ativo'] == (st['status'] == 'Ativos')
        termo = st['busca'].lower()
        with ui.element('div').classes('card p-4 w-full'):
            if aba_atual == 'usuarios':
                lista = [u for u in USUARIOS if filtro_status(u) and (st['perfil'] == 'Todos' or u['perfil'] == st['perfil'])
                         and (not termo or termo in f"{u['nome']} {u['email']} {cargo_nome(u['cargo_id'])} {u['departamento'] or ''}".lower())]
                g = tabela([t('Usuário'), t('Cargo'), t('Perfil de acesso'), t('Depto.'), t('Acesso'), t('Status'), ''],
                           '2.1fr 1.4fr 1.3fr .7fr 1fr .7fr 44px')
                with g:
                    for u in lista:
                        with ui.element('div').classes('contents row-hover'):
                            with ui.element('div').classes('td gap-2 cursor-pointer').on('click', lambda u=u: dlg_usuario(holder, atualizar, u)):
                                avatar(u['nome'])
                                with ui.column().classes('gap-0 min-w-0'):
                                    ui.label(u['nome'])
                                    ui.label(u['email']).classes('muted text-xs')
                            ui.label(cargo_nome(u['cargo_id'])).classes('td')
                            if u['perfil'] == 'DEV':
                                with ui.element('div').classes('td'):
                                    ui.label(t('Developer • master')).classes('pill').style('background:#1f1d3a;color:#fff')
                            else:
                                ui.label(perfil_info(u['perfil'])['nome']).classes('td')
                            ui.label(u['departamento'] or '—').classes('td')
                            if not u['tem_senha']:
                                ui.label(t('Sem senha')).classes('td').style('color:#c26c00')
                            elif u['trocar_senha']:
                                ui.label(t('1º acesso pendente')).classes('td').style('color:#c26c00')
                            else:
                                ui.label((u['ultimo_acesso'].strftime('%d/%m %H:%M') if u['ultimo_acesso'] else t('Nunca entrou'))).classes('td muted')
                            with ui.element('div').classes('td'):
                                status_pill(u['ativo'])
                            with ui.element('div').classes('td'):
                                with ui.button(icon='more_horiz').props('flat dense round'):
                                    with ui.menu():
                                        ui.menu_item(t('Editar / redefinir senha'), lambda u=u: dlg_usuario(holder, atualizar, u))
                                        ui.menu_item((t('Desativar') if u['ativo'] else t('Ativar')),
                                                     lambda u=u: alternar_ativo(u, 'Usuário', atualizar))
                                        ui.separator()
                                        ui.menu_item(t('Excluir'), lambda u=u: excluir_usuario_ui(holder, u, atualizar))
                if not lista:
                    vazio(t('Nenhum usuário para os filtros selecionados.'))
                ui.label(t('{n_lista} usuário(s)', n_lista=len(lista))).classes('muted text-[13px] mt-2')
            elif aba_atual == 'cargos':
                lista = [c for c in CARGOS if filtro_status(c) and (not termo or termo in f"{c['nome']} {c['descricao']}".lower())]
                g = tabela([t('Cargo'), t('Descrição'), t('Perfil padrão'), t('Usuários'), t('Status'), ''], '1.6fr 1.8fr 1.3fr .7fr .7fr 44px')
                with g:
                    for c in lista:
                        n = sum(1 for u in USUARIOS if u['cargo_id'] == c['id'])
                        with ui.element('div').classes('contents row-hover'):
                            ui.label(c['nome']).classes('td font-semibold cursor-pointer').on('click', lambda c=c: dlg_cargo(holder, atualizar, c))
                            ui.label(c['descricao'] or '—').classes('td muted')
                            ui.label(perfil_info(c['perfil_padrao'])['nome'] if c['perfil_padrao'] else '—').classes('td')
                            ui.label(str(n)).classes('td justify-center')
                            with ui.element('div').classes('td'):
                                status_pill(c['ativo'])
                            with ui.element('div').classes('td'):
                                with ui.button(icon='more_horiz').props('flat dense round'):
                                    with ui.menu():
                                        ui.menu_item(t('Editar'), lambda c=c: dlg_cargo(holder, atualizar, c))
                                        ui.menu_item((t('Desativar') if c['ativo'] else t('Ativar')),
                                                     lambda c=c: alternar_ativo(c, 'Cargo', atualizar))
                                        ui.separator()
                                        ui.menu_item(t('Excluir'), lambda c=c: excluir_cargo_ui(holder, c, atualizar))
                if not lista:
                    vazio(t('Nenhum cargo para os filtros selecionados.'))
                ui.label(t('{n_lista} cargo(s) • cargos inativos não aparecem para novos usuários', n_lista=len(lista))).classes('muted text-[13px] mt-2')
            elif aba_atual == 'departamentos':
                painel_departamentos(holder, st, atualizar, filtro_status, termo)
            else:
                for p in PERFIS_DB:
                    rascunho.setdefault(p['codigo'], dict(MATRIZ.get(p['codigo'], {})))
                with ui.row().classes('w-full items-center gap-2'):
                    ui.icon('info', color='indigo-6')
                    ui.label(t('Total: em qualquer vaga visível. Restrito: RH → só nas vagas que conduz; '
                             'Gestor/MD → só nas vagas do seu departamento. Developer e Administrador sempre têm acesso total.')
                             ).classes('text-[13px] flex-1')
                    ui.button(t('Salvar permissões'), icon='save', on_click=salvar_matriz).props('no-caps unelevated color=indigo-7')
                larg = '2.2fr ' + ' '.join(['1fr'] * len(PERFIS_DB))
                with ui.element('div').classes('w-full overflow-x-auto mt-3'):
                    with ui.element('div').classes('min-w-[980px]').style(f'display:grid;grid-template-columns:{larg}'):
                        ui.label(t('Permissão')).classes('th')
                        for p in PERFIS_DB:
                            with ui.column().classes('th gap-0'):
                                ui.label(p['nome'])
                                ui.label((t('por departamento') if p['escopo'] == 'departamento' else t('todas as vagas'))).classes('muted text-[10px] font-normal')
                        grupo = None
                        for perm in PERMISSOES_DB:
                            if perm['grupo'] != grupo:
                                grupo = perm['grupo']
                                ui.label(grupo.upper()).classes('text-[11px] font-semibold muted pt-3 pb-1').style(
                                    f'grid-column:1 / span {len(PERFIS_DB) + 1}')
                            ui.label(perm['descricao']).classes('td text-[13px]')
                            for p in PERFIS_DB:
                                cod = p['codigo']
                                with ui.element('div').classes('td'):
                                    if cod in ('ADMIN', 'DEV'):
                                        ui.label(t('Total')).classes('muted text-[13px]')
                                        continue
                                    def mudar(ev, cod=cod, k=perm['codigo']):
                                        if ev.value:
                                            rascunho[cod][k] = ev.value
                                        else:
                                            rascunho[cod].pop(k, None)
                                    ui.select({k: t(x) for k, x in ALCANCES.items()}, value=rascunho[cod].get(perm['codigo']), on_change=mudar
                                              ).props('dense outlined options-dense').classes('w-full')
                pendentes = [p for p, m in rascunho.items() if p not in ('ADMIN', 'DEV') and m != MATRIZ.get(p, {})]
                ui.label(t('Alterações valem para todos os usuários do perfil assim que forem salvas.')).classes('muted text-[13px] mt-2')
                if pendentes:
                    ui.label(t('Há alterações não salvas.')).classes('text-[13px]').style('color:#c26c00')
    with ui.column().classes('w-full gap-3'):
        busca = ui.input(placeholder=t('Buscar por nome, e-mail, cargo, código ou departamento...'),
                         on_change=lambda e: (st.update(busca=(e.value or '').strip()), corpo.refresh())).props(
            'outlined dense clearable debounce=300').classes('w-full max-w-md bg-white')
        with busca.add_slot('prepend'):
            ui.icon('search')
        corpo()
 