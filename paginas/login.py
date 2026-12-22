"""Login, primeiro acesso, troca de senha e segredo da sessão.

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
# Login, primeiro acesso e troca de senha
# =====================================================================
FALHAS = {}  # e-mail -> (tentativas, bloqueado_ate)
MAX_TENTATIVAS, BLOQUEIO_SEG = 5, 300
def sair():
    registrar_acesso('logout')
    try:
        app.storage.user.clear()
    except Exception:  # noqa: BLE001
        pass
    ui.navigate.to('/login')
def entrar(uid):
    app.storage.user['uid'] = uid
    app.storage.user['ultimo'] = time.time()
    db.carregar_cadastros(USUARIOS, CARGOS)  # traz último acesso e status atualizados
    atualizar_responsaveis()
    u = sessao()
    registrar_acesso('login')
    ui.navigate.to('/trocar-senha' if u and u['trocar_senha'] else '/inicio')
def tela_login(conteudo):
    ui.add_head_html(CSS)
    ui.colors(primary='#4f46e5')
    ui.query('body').style('background:#f5f6fb')
    with ui.row().classes('w-full justify-end'):  # v0.31: idioma no canto superior direito
        seletor_idioma()
    with ui.column().classes('w-full items-center justify-center').style('min-height:85vh'):
        with ui.element('div').classes('card p-8 w-[420px] max-w-[95vw]'):
            with ui.row().classes('items-center gap-3 mb-4 no-wrap'):
                with ui.element('div').classes('icbox').style('background:linear-gradient(135deg,#6d5dfc,#8b5cf6)'):
                    ui.icon('groups', color='white').classes('text-3xl')
                with ui.column().classes('gap-0'):
                    ui.label(t('Central de RH')).classes('text-[20px] font-bold')
                    ui.label(t('Recrutamento & Seleção') + ' • MCB - HR&GA').classes('muted text-sm')
            conteudo()
@ui.page('/login')
def pg_login():
    if sessao():
        return RedirectResponse('/')
    def formulario_login():
        ui.label(t('Entrar')).classes('text-[18px] font-bold')
        email = ui.input(t('E-mail corporativo')).classes('w-full').props('outlined autofocus')
        senha = ui.input(t('Senha'), password=True, password_toggle_button=True).classes('w-full').props('outlined')
        def tentar():
            m = (email.value or '').strip().lower()
            n, ate = FALHAS.get(m, (0, 0))
            ip = ip_cliente()
            resta_ip = ip_bloqueado(ip)
            if ate > time.time() or resta_ip:
                espera = max(int(ate - time.time()), resta_ip)
                registrar_acesso('login_bloqueado', 'Tentativa durante o bloqueio' + (' (por IP)' if resta_ip else ''), email=m)
                ui.notify(t('Muitas tentativas. Aguarde {n} min.', n=espera // 60 + 1), type='warning')
                return
            uid = db.autenticar(m, senha.value or '')
            if not uid:
                n += 1
                FALHAS[m] = (0, time.time() + BLOQUEIO_SEG) if n >= MAX_TENTATIVAS else (n, 0)
                ip_bloq = registrar_falha_ip(ip)
                registrar_acesso('login_falha', 'Senha incorreta, usuário inexistente ou inativo'
                                 + (' — conta bloqueada por 5 min' if n >= MAX_TENTATIVAS else '')
                                 + (' — IP bloqueado por 5 min' if ip_bloq else ''), email=m)
                ui.notify(t('E-mail ou senha inválidos, ou usuário inativo.'), type='negative')
                return
            FALHAS.pop(m, None)
            entrar(uid)
        senha.on('keydown.enter', tentar)
        ui.button(t('Entrar'), on_click=tentar).props('no-caps unelevated color=indigo-7').classes('w-full mt-2')
        ui.label(t('Esqueceu a senha? Peça a um administrador para redefini-la.')).classes('muted text-xs mt-2')
    def formulario_primeiro_acesso():
        ui.label(t('Primeiro acesso')).classes('text-[18px] font-bold')
        ui.label(t('Nenhum usuário com senha foi encontrado. Crie o administrador do sistema.')).classes('muted text-[13px]')
        nome = ui.input(t('Nome completo')).classes('w-full').props('outlined')
        email = ui.input(t('E-mail corporativo')).classes('w-full').props('outlined')
        s1 = ui.input(t('Senha'), password=True, password_toggle_button=True).classes('w-full').props('outlined')
        s2 = ui.input(t('Confirmar senha'), password=True).classes('w-full').props('outlined')
        def criar():
            if db.existe_login():  # alguém concluiu antes
                ui.navigate.to('/login')
                return
            n, m = (nome.value or '').strip(), (email.value or '').strip().lower()
            if len(n) < 3 or not EMAIL_OK.match(m):
                ui.notify(t('Informe nome e e-mail válidos.'), type='warning')
                return
            if (erro := senha_fraca(s1.value)) or s1.value != s2.value:
                ui.notify(erro or t('As senhas não conferem.'), type='warning')
                return
            cargo = next((c for c in CARGOS if c['perfil_padrao'] == 'ADMIN'), CARGOS[0] if CARGOS else None)
            if not cargo:
                ui.notify(t('Nenhum cargo cadastrado. Rode a migração 0004.'), type='negative')
                return
            existente = next((x for x in USUARIOS if x['email'] == m), None)
            dados = dict(existente or {}, nome=n, email=m, cargo_id=existente['cargo_id'] if existente else cargo['id'],
                         departamento=existente['departamento'] if existente else None, perfil='ADMIN', ativo=True)
            uid = _tentar(db.salvar_usuario, dados, senha=s1.value, trocar_senha=False)
            if uid is None:
                return
            db.carregar_cadastros(USUARIOS, CARGOS)
            app.storage.user['uid'] = uid
            log(f'Primeiro acesso: administrador {n} criado')
            entrar(uid)
        ui.button(t('Criar administrador e entrar'), on_click=criar).props('no-caps unelevated color=indigo-7').classes('w-full mt-2')
    tela_login(formulario_login if db.existe_login() else formulario_primeiro_acesso)
@ui.page('/trocar-senha')
def pg_trocar_senha():
    u = sessao()
    if not u:
        return RedirectResponse('/login')
    def formulario():
        obrig = u['trocar_senha']
        ui.label(t('Definir nova senha') if obrig else t('Trocar senha')).classes('text-[18px] font-bold')
        if obrig:
            ui.label(t('Sua senha é provisória. Crie uma senha pessoal para continuar.')).classes('muted text-[13px]')
        atual = ui.input(t('Senha atual (provisória)') if obrig else t('Senha atual'), password=True).classes('w-full').props('outlined')
        s1 = ui.input(t('Nova senha'), password=True, password_toggle_button=True).classes('w-full').props('outlined')
        s2 = ui.input(t('Confirmar nova senha'), password=True).classes('w-full').props('outlined')
        ui.label(t('Mínimo 8 caracteres, com letras e números.')).classes('muted text-xs')
        def salvar():
            if not db.autenticar(u['email'], atual.value or ''):
                ui.notify(t('Senha atual incorreta.'), type='negative')
                return
            if (erro := senha_fraca(s1.value)) or s1.value != s2.value:
                ui.notify(erro or t('As senhas não conferem.'), type='warning')
                return
            if s1.value == atual.value:
                ui.notify(t('A nova senha deve ser diferente da atual.'), type='warning')
                return
            if _tentar(db.definir_senha, u['id'], s1.value, False) is None:
                return
            u.update(trocar_senha=False, tem_senha=True)
            log('Senha alterada pelo próprio usuário')
            ui.notify(t('Senha alterada.'), type='positive')
            ui.navigate.to('/')
        with ui.row().classes('w-full justify-end gap-2 mt-2'):
            if not obrig:
                ui.button(t('Cancelar'), on_click=lambda: ui.navigate.to('/')).props('flat no-caps')
            else:
                ui.button(t('Sair'), on_click=sair).props('flat no-caps')
            ui.button(t('Salvar senha'), on_click=salvar).props('no-caps unelevated color=indigo-7')
    tela_login(formulario)
def segredo_sessao():
    """Chave que assina o cookie de sessão. Fica em .segredo_sessao (não versionar) ou em RH_SEGREDO."""
    if os.environ.get('RH_SEGREDO'):
        return os.environ['RH_SEGREDO']
    arq = BASE_DIR / '.segredo_sessao'
    if not arq.exists():
        arq.write_text(secrets.token_hex(32), encoding='utf-8')
    return arq.read_text(encoding='utf-8').strip()
 