"""Sessão por inatividade e registro de acessos — LGPD (v0.22).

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
# v0.22 — sessão por inatividade e registro de acessos (LGPD)
# ---------------------------------------------------------------------
EVENTOS_ACESSO = {'login': 'Login', 'login_falha': 'Login com falha', 'login_bloqueado': 'Login bloqueado',
                  'logout': 'Saída', 'timeout': 'Sessão expirada', 'consulta': 'Consulta a candidatos',
                  'exportacao': 'Exportação de dados'}
def minutos_sessao():
    try:
        return min(480, max(5, int(PARAM.get('sessao_minutos') or 30)))
    except (TypeError, ValueError):
        return 30
def _ip():
    try:
        return ui.context.client.request.client.host
    except Exception:  # noqa: BLE001
        return ''
def registrar_acesso(evento, detalhe='', email=None):
    """Nunca interrompe a ação do usuário: se o MySQL falhar, só avisa no terminal."""
    u = sessao()
    try:
        db.registrar_acesso(evento, u['id'] if u else None, email if email is not None else (u['email'] if u else ''),
                            detalhe, _ip())
    except Exception as erro:  # noqa: BLE001
        print('Registro de acesso não gravado:', erro)
def script_inatividade():
    """Sem mexer em mouse/teclado pelo tempo configurado, o navegador vai para /sair-inativo."""
    ms = minutos_sessao() * 60 * 1000
    ui.add_body_html(f"""<script>
    (function() {{
      let t;
      const reinicia = () => {{ clearTimeout(t); t = setTimeout(() => {{ window.location.href = '/sair-inativo'; }}, {ms}); }};
      ['mousemove', 'mousedown', 'keydown', 'scroll', 'touchstart'].forEach(e => document.addEventListener(e, reinicia, {{passive: true}}));
      reinicia();
    }})();
    </script>""")
@ui.page('/sair-inativo')
def pg_sair_inativo():
    if sessao():
        registrar_acesso('timeout', f'Sessão encerrada por inatividade ({minutos_sessao()} min)')
    try:
        app.storage.user.clear()
    except Exception:  # noqa: BLE001
        pass
    return RedirectResponse('/login?inativo=1')
@ui.page('/acessos')
def pg_acessos():
    """4.2: logins, falhas, saídas, sessões expiradas, consultas a candidatos e exportações."""
    if (r := guarda('admin.cadastros')) is not None:
        return r
    holder = layout('acessos')
    nomes = {x['id']: x['nome'] for x in USUARIOS}
    st = dict(de=hoje() - timedelta(days=7), ate=hoje(), itens=[])
    with titulo_secao(t('Registro de acessos'), t('Quem entrou, quem tentou entrar e quem consultou ou exportou dados de candidatos.')):
        ui.button(t('Exportar (CSV)'), icon='download', on_click=lambda: exportar()).props('outline no-caps color=indigo-7')
    with ui.row().classes('w-full items-center gap-2 mt-2'):
        i_de = ui.input(t('De'), value=st['de'].isoformat()).props('outlined dense type=date').classes('w-40')
        i_ate = ui.input(t('Até'), value=st['ate'].isoformat()).props('outlined dense type=date').classes('w-40')
        s_ev = ui.select({'': t('Todos os eventos'), **{k: t(x) for k, x in EVENTOS_ACESSO.items()}}, value='', label=t('Evento')).props('outlined dense').classes('w-56')
        i_txt = ui.input(t('E-mail ou detalhe contém')).props('outlined dense clearable').classes('w-56')
        ui.button(t('Buscar'), icon='search', on_click=lambda: buscar()).props('unelevated no-caps color=indigo-9')
        ui.space()
        n_min = ui.number(t('Encerrar sessão após (min)'), value=minutos_sessao(), min=5, max=480, format='%d').props('outlined dense').classes('w-56')
        def salvar_min():
            v = str(min(480, max(5, int(n_min.value or 30))))
            try:
                db.salvar_parametros({'sessao_minutos': v})
            except Exception as erro:  # noqa: BLE001
                _avisar(t('Erro ao salvar no MySQL: {mensagem_erro}', mensagem_erro=db.mensagem_erro(erro)))
                return
            PARAM['sessao_minutos'] = v
            log(f'Tempo de sessão por inatividade alterado para {v} min')
            ui.notify(t('Tempo de sessão salvo. Vale a partir da próxima página aberta.'), type='positive')
        ui.button(t('Salvar'), on_click=salvar_min).props('flat no-caps color=indigo-7')
    def _datas():
        try:
            de = date.fromisoformat(i_de.value) if i_de.value else st['de']
            ate = date.fromisoformat(i_ate.value) if i_ate.value else st['ate']
        except ValueError:
            return st['de'], st['ate']
        return (de, ate) if de <= ate else (ate, de)
    def buscar():
        de, ate = _datas()
        try:
            st['itens'] = db.consultar_acessos(de, ate, s_ev.value or '', (i_txt.value or '').strip())
        except Exception as erro:  # noqa: BLE001
            _avisar(t('Erro ao consultar o MySQL: {mensagem_erro}', mensagem_erro=db.mensagem_erro(erro)))
            return
        st['de'], st['ate'] = de, ate
        lista.refresh()
    def exportar():
        if not st['itens']:
            ui.notify(t('Faça uma busca antes de exportar.'), type='warning')
            return
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=';')
        w.writerow(['Quando', 'Usuário', 'E-mail', 'Evento', 'Detalhe', 'IP'])
        for a in st['itens']:
            w.writerow([a['quando'].strftime('%d/%m/%Y %H:%M:%S'), nomes.get(a['usuario_id'], ''), a['email'],
                        EVENTOS_ACESSO.get(a['evento'], a['evento']), a['detalhe'], a['ip']])
        dados, nome = buf.getvalue().encode('utf-8-sig'), f"acessos_{st['de']:%Y%m%d}_{st['ate']:%Y%m%d}.csv"
        if hasattr(ui.download, 'content'):
            ui.download.content(dados, nome)
        else:
            ui.download(dados, nome)
    @ui.refreshable
    def lista():
        itens = st['itens']
        falhas = sum(a['evento'] in ('login_falha', 'login_bloqueado') for a in itens)
        with grade(None, 190).classes('mt-2'):
            kpi('login', COR_RECR, '#fff', t('Logins'), sum(a['evento'] == 'login' for a in itens), t('no período'), lambda: None)
            kpi('gpp_maybe', '#b42318', '#fff', t('Falhas / bloqueios'), falhas, t('no período'), lambda: None)
            kpi('visibility', COR_APROV, '#fff', t('Consultas a candidatos'), sum(a['evento'] == 'consulta' for a in itens), t('no período'), lambda: None)
            kpi('download', COR_SOLIC, '#fff', t('Exportações'), sum(a['evento'] == 'exportacao' for a in itens), t('no período'), lambda: None)
        with ui.element('div').classes('card p-3 w-full mt-3'):
            if not itens:
                vazio(t('Nenhum acesso encontrado com esses filtros.'))
            for a in itens[:1000]:
                alerta = a['evento'] in ('login_falha', 'login_bloqueado')
                with ui.row().classes('w-full no-wrap items-start gap-2 py-1 border-b border-[#eef0f5]'):
                    ui.label(a['quando'].strftime('%d/%m/%Y %H:%M:%S')).classes('muted text-[12px] w-36 shrink-0')
                    ui.label(t(EVENTOS_ACESSO.get(a['evento'], a['evento']))).classes('text-[12px] w-40 shrink-0 font-semibold').style(
                        'color:#b42318' if alerta else '')
                    ui.label(nomes.get(a['usuario_id']) or a['email'] or '—').classes('text-[12px] w-52 shrink-0 truncate')
                    ui.label(a['detalhe']).classes('text-[12px] flex-1')
                    ui.label(a['ip']).classes('muted text-[11px] w-28 shrink-0 text-right')
            if len(itens) > 1000:
                ui.label(t('Exibindo 1.000 na tela; o CSV traz todos os registros encontrados.')).classes('muted text-xs mt-2')
    buscar()
 