"""Ficha do candidato, banco de talentos, anexos, PDF e LGPD (retenção, exclusão a pedido e anonimização).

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
# PÁGINA — Entrevistas
# =====================================================================
# =====================================================================
# PÁGINA — Ficha do candidato (cadastro único) e banco de talentos
# =====================================================================
# Chaves de ordenação do banco de talentos (v0.26)
def _n_ativas(p):
    return sum(1 for c in candidaturas_de(p['id']) if cand_ativo(c) and vaga(c['vaga_id']) and em_andamento(vaga(c['vaga_id'])))
ORD_PESSOAS = {
    'nome': lambda p: chave_texto(p['nome']),
    'candidaturas': lambda p: (_n_ativas(p), len(candidaturas_de(p['id'])), chave_texto(p['nome'])),
    'ultima': lambda p: ((ultima_candidatura(p) or {}).get('data') or date.min, chave_texto(p['nome'])),
    'criado': lambda p: (p.get('criado_em') or date.min, chave_texto(p['nome'])),
}
def tabela_pessoas(termo, st_ord=None, ao_mudar=None):
    lista = [p for p in PS() if not termo or termo in f"{p['nome']} {p['email']} {' '.join(p['tags'])}".lower()]
    st_ord = st_ord if st_ord is not None else estado_tabela('nome')
    ao_mudar = ao_mudar or (lambda: None)
    lista = ordenar(lista, st_ord, ORD_PESSOAS)
    pagina, total, paginas = paginar(lista, st_ord)
    with ui.element('div').classes('card p-4 w-full mt-3'):
        if pode('admin.cadastros'):
            ui.button(t('Retenção e privacidade (LGPD)'), icon='policy',
                      on_click=lambda: ui.navigate.to('/privacidade/retencao')).props('no-caps outline dense color=indigo-7').classes('mb-2')
        g = tabela_ord([(t('Candidato'), 'nome'), (t('Candidaturas'), 'candidaturas'), (t('Última candidatura'), 'ultima'),
                        (t('Competências'), None), (t('Cadastrado em'), 'criado')], '1.8fr .9fr 1.9fr 1.7fr 1fr', st_ord, ao_mudar)
        with g:
            for p in pagina:
                cs = candidaturas_de(p['id'])
                ult = ultima_candidatura(p)
                vo = vaga(ult['vaga_id']) if ult else None
                ativas = sum(1 for c in cs if cand_ativo(c) and vaga(c['vaga_id']) and em_andamento(vaga(c['vaga_id'])))
                abrir = lambda p=p: ui.navigate.to(f"/candidato/{p['id']}")
                with ui.element('div').classes('contents row-hover'):
                    with ui.element('div').classes('td gap-2 cursor-pointer').on('click', abrir):
                        avatar(p['nome'])
                        with ui.column().classes('gap-0 min-w-0'):
                            ui.label(p['nome']).classes('link text-[14px]')
                            ui.label(email_pessoa(p)).classes('muted text-xs')
                    ui.label(t('{ativas} em processo / {n_cs}', ativas=ativas, n_cs=len(cs))).classes('td')
                    with ui.element('div').classes('td gap-1 flex-wrap'):
                        if ult and vo:
                            ui.label(f"{vo['titulo']} • {COLUNAS[ult['col']][0]}")
                            status_pill_cand(ult)
                        else:
                            ui.label(t('— sem candidatura —')).classes('muted')
                    with ui.element('div').classes('td flex-wrap'):
                        for tg in p['tags']:
                            ui.label(tg).classes('tag')
                    ui.label(fmt(p['criado_em'])).classes('td')
        if not lista:
            vazio(t('Nenhuma pessoa encontrada.'))
        rodape_paginacao(st_ord, total, paginas, ao_mudar, t('pessoa(s) no cadastro'))
def dlg_pessoa(holder, p, depois):
    """Edita os dados da pessoa (valem para todas as candidaturas dela)."""
    if negar('cand.gerenciar'):
        return
    versao_ini = p.get('versao')
    d, card = novo_dialogo(holder, t('Editar dados — {nome}', nome=p['nome']), 580)
    with card:
        nome = ui.input(t('Nome completo *'), value=p['nome'], validation=v_obrigatorio('Informe o nome completo (mínimo 3 caracteres)', 3)).classes('w-full').props('outlined maxlength=120')
        with ui.row().classes('w-full no-wrap'):
            email = ui.input(t('E-mail'), value=p['email'], validation=v_email()).classes('flex-1').props('outlined maxlength=160')
            tel = ui.input(t('Telefone'), value=p['telefone']).classes('w-44').props('outlined maxlength=40')
        linkedin = ui.input(t('LinkedIn'), value=p['linkedin']).classes('w-full').props('outlined maxlength=255')
        tags = ui.input(t('Competências (separe por vírgula)'), value=', '.join(p['tags'])).classes('w-full').props('outlined')
        resumo = ui.textarea(t('Resumo do perfil'), value=p['resumo']).classes('w-full').props('outlined autogrow maxlength=4000')
        indic = secao_indicacao(p)
        ui.label(t('Nome, e-mail e competências também são atualizados em todas as candidaturas desta pessoa.')).classes('muted text-xs')
    def salvar():
        n = (nome.value or '').strip()
        m = (email.value or '').strip().lower()
        campos_ok = validar_campos(nome, email)
        if not (indic['validar']() and campos_ok):
            aviso_campos()
            return
        outra = pessoa_por_email(m)
        if outra and outra['id'] != p['id']:
            email.error = f"Já existe outro cadastro com este e-mail: {outra['nome']}."
            return
        if desatualizado(p, PESSOAS, versao_ini):
            d.close()
            depois()
            return
        novo = dict(p, nome=n, email=m, telefone=(tel.value or '').strip(), linkedin=(linkedin.value or '').strip(),
                    tags=[x.strip() for x in (tags.value or '').split(',') if x.strip()], resumo=(resumo.value or '').strip(),
                    **indic['dados']())
        chaves_ind = ('indicado', 'indicacao_nome', 'indicacao_email', 'indicacao_depto', 'indicacao_notas')
        mudou_ind = any((p.get(k) or '') != (novo.get(k) or '') for k in chaves_ind)
        try:
            db.salvar_pessoa(novo)
        except db.Conflito:
            recarregar_pessoa(p)
            _avisar(MSG_CONFLITO, 'warning')
            d.close()
            depois()
            return
        except Exception as erro:  # noqa: BLE001
            _avisar(t('Erro ao salvar no MySQL — a alteração NÃO foi gravada: {mensagem_erro}', mensagem_erro=db.mensagem_erro(erro)))
            return
        p.update(novo)
        sincronizar_candidaturas(p)
        PESSOAS.sort(key=lambda x: x['nome'].lower())
        log(f'Cadastro do candidato atualizado: {n}' + (' (indicação de colaborador MCB alterada)' if mudou_ind else ''))
        d.close()
        ui.notify(t('Dados salvos.'), type='positive')
        depois()
    botoes(d, card, t('Salvar'), salvar)
    d.open()
def excluir_pessoa_ui(holder, p):
    if negar('cand.gerenciar'):
        return
    if candidaturas_de(p['id']):
        ui.notify(t('Esta pessoa ainda tem candidaturas. Exclua as candidaturas antes de excluir o cadastro.'), type='warning')
        return
    def go():
        try:
            db.excluir_pessoa(p)
        except db.Conflito:
            recarregar_pessoa(p)
            _avisar(MSG_CONFLITO, 'warning')
            return
        except Exception as erro:  # noqa: BLE001
            _avisar(db.mensagem_erro(erro))
            return
        PESSOAS.remove(p)
        OBS[:] = [o for o in OBS if o['pessoa_id'] != p['id']]
        ANEXOS[:] = [a for a in ANEXOS if a['pessoa_id'] != p['id']]
        processar_exclusao_arquivos()  # os arquivos estão na fila; se algum falhar, será tentado de novo
        log(f"Cadastro de candidato excluído: {p['nome']}")
        ui.navigate.to('/candidatos?modo=pessoas')
    dlg_confirmar(holder, t('Excluir cadastro'), t('Excluir o cadastro de {nome}? As observações também serão apagadas.', nome=p['nome']),
                  t('Excluir'), go)
def adicionar_obs(p, texto, cand_id):
    if negar('cand.gerenciar'):
        return False
    txt0 = (texto or '').strip()
    if len(txt0) < 2:
        ui.notify(t('Escreva a observação.'), type='warning')
        return False
    u = sessao()
    o = dict(id=None, pessoa_id=p['id'], cand_id=cand_id, quando=datetime.now().replace(microsecond=0),
             autor=u['nome'] if u else '', texto=txt0[:2000])
    if _tentar(db.inserir_observacao, o) is None:
        return False
    OBS.insert(0, o)
    return True
def excluir_obs_ui(holder, o, depois):
    def go():
        if _tentar(db.excluir_observacao, o['id']) is None:
            return
        if o in OBS:
            OBS.remove(o)
        depois()
    dlg_confirmar(holder, t('Excluir observação'), t('Excluir esta observação?'), t('Excluir'), go)
# ---------- currículos e anexos (v0.16)
TIPOS_ANEXO = ['Currículo', 'Carta de apresentação', 'Certificado', 'Portfólio', 'Outro']
EXT_ANEXO = {'.pdf', '.doc', '.docx', '.odt', '.rtf', '.txt', '.jpg', '.jpeg', '.png'}
MAX_ANEXO_MB = 10
def pasta_anexos():
    """Pasta onde os arquivos ficam no servidor. Pode ser trocada pela variável RH_ANEXOS."""
    p = Path(os.environ.get('RH_ANEXOS') or BASE_DIR / 'anexos')
    p.mkdir(parents=True, exist_ok=True)
    return p
def caminho_anexo(a):
    return pasta_anexos() / Path(a['arquivo']).name  # .name impede sair da pasta
def apagar_arquivo(a):
    try:
        caminho_anexo(a).unlink(missing_ok=True)
    except OSError as erro:
        print('Não foi possível apagar o arquivo do anexo:', erro)
def tamanho_txt(n):
    return f'{n / 1024 / 1024:.1f} MB' if n >= 1024 * 1024 else f'{max(1, round(n / 1024))} KB'
def baixar_anexo(a, p):
    if not dados_pessoa_ok(p):
        ui.notify(t('Seu perfil não pode ver os documentos deste candidato.'), type='warning')
        return
    try:
        dados = caminho_anexo(a).read_bytes()
    except OSError:
        ui.notify(t('Arquivo não encontrado no servidor. Ele pode ter sido movido ou apagado da pasta anexos.'), type='negative')
        return
    if hasattr(ui.download, 'content'):  # NiceGUI 2.14+ / 3.x
        ui.download.content(dados, a['nome'])
    else:
        ui.download(dados, a['nome'])
    log(f"Anexo baixado: {a['nome']} ({p['nome']})")
def excluir_anexo_ui(holder, a, depois):
    if negar('cand.gerenciar'):
        return
    def go():
        if _tentar(db.excluir_anexo, a['id']) is None:
            return
        processar_exclusao_arquivos()  # o arquivo está na fila; se falhar, será tentado de novo
        if a in ANEXOS:
            ANEXOS.remove(a)
        p = pessoa(a['pessoa_id'])
        log(f"Anexo excluído: {a['nome']}" + (f" ({p['nome']})" if p else ''))
        depois()
    dlg_confirmar(holder, t('Excluir anexo'), t('Excluir “{nome}”? O arquivo será apagado do servidor.', nome=a['nome']), t('Excluir'), go)
def card_anexos(holder, p, gerencia, dados_ok, depois, st=None):
    anexos = [a for a in ANEXOS if a['pessoa_id'] == p['id']]
    with ui.element('div').classes('card p-4 w-full'):
        ui.label(t('Currículo e anexos ({n_anexos})', n_anexos=len(anexos))).classes('font-bold')
        if not dados_ok:
            ui.label(t('Os documentos deste candidato estão ocultos para o seu perfil.')).classes('muted text-[13px] mt-1')
            return
        if gerencia:
            tipo = ui.select({x: t(x) for x in TIPOS_ANEXO}, value=TIPOS_ANEXO[0], label=t('Tipo do documento')).classes('w-full mt-2').props('outlined dense')
            async def ao_enviar(e):
                if negar('cand.gerenciar'):
                    return
                if hasattr(e, 'file'):  # NiceGUI 3.x
                    nome, dados = e.file.name, await e.file.read()
                else:  # NiceGUI 2.x
                    nome, dados = e.name, e.content.read()
                nome = Path(nome or 'arquivo').name[:200]
                ext = Path(nome).suffix.lower()
                if ext not in EXT_ANEXO:
                    ui.notify(t('Tipo de arquivo não permitido. Use PDF, Word, TXT ou imagem.'), type='warning')
                    return
                if len(dados) > MAX_ANEXO_MB * 1024 * 1024:
                    ui.notify(t('Arquivo maior que {MAX_ANEXO_MB} MB.', MAX_ANEXO_MB=MAX_ANEXO_MB), type='warning')
                    return
                u = sessao()
                a = dict(id=None, pessoa_id=p['id'], tipo=tipo.value, nome=nome,
                         arquivo=f"{p['id']}_{secrets.token_hex(8)}{ext}", tamanho=len(dados),
                         quando=datetime.now().replace(microsecond=0), autor=u['nome'] if u else '')
                try:
                    caminho_anexo(a).write_bytes(dados)
                except OSError as erro:
                    ui.notify(t('Não foi possível salvar o arquivo no servidor: {erro}', erro=erro), type='negative')
                    return
                if _tentar(db.inserir_anexo, a) is None:
                    apagar_arquivo(a)  # sem registro no banco, não deixa arquivo solto
                    return
                ANEXOS.insert(0, a)
                log(f"Anexo enviado: {nome} ({a['tipo']}) — {p['nome']}")
                ui.notify(t('{nome} anexado.', nome=nome), type='positive')
                depois()
            ui.upload(label=t('Enviar arquivo (até {MAX_ANEXO_MB} MB)', MAX_ANEXO_MB=MAX_ANEXO_MB), on_upload=ao_enviar, auto_upload=True,
                      max_file_size=MAX_ANEXO_MB * 1024 * 1024).props(
                f"flat bordered color=indigo-7 accept=\"{','.join(sorted(EXT_ANEXO))}\"").classes('w-full mt-2')
            ui.label(t('PDF, Word, TXT ou imagem. Os arquivos ficam no servidor do portal, visíveis só para perfis com acesso '
                     'aos dados do candidato.')).classes('muted text-xs')
        if st is not None and any(a['nome'].lower().endswith('.pdf') for a in anexos):
            ui.switch(t('Exibir o PDF mais recente automaticamente'), value=pdf_auto(),
                      on_change=lambda e: (definir_pdf_auto(e.value), st.update(ver=None), depois())
                      ).props('dense color=indigo-7').classes('mt-2 text-[13px]')
        if not anexos:
            ui.label(t('Nenhum documento anexado.')).classes('muted text-[13px] mt-2')
        for a in anexos:
            with ui.row().classes('w-full items-center no-wrap gap-2 py-2').style('border-bottom:1px solid #f0f1f6'):
                ui.icon('picture_as_pdf' if a['nome'].lower().endswith('.pdf') else 'description', color='indigo-6')
                with ui.column().classes('gap-0 flex-1 min-w-0'):
                    ui.label(a['nome']).classes('link text-[13px]').style('overflow-wrap:anywhere').on(
                        'click', lambda a=a: baixar_anexo(a, p))
                    ui.label(f"{a['tipo']} • {tamanho_txt(a['tamanho'])} • {a['quando'].strftime('%d/%m/%Y')} • {a['autor'] or '—'}"
                             ).classes('muted text-[11px]')
                if st is not None and a['nome'].lower().endswith('.pdf'):
                    ui.button(icon='visibility', on_click=lambda a=a: (st.update(ver=a['id']), depois())).props(
                        'flat dense round size=sm color=indigo-7').tooltip(t('Exibir no visualizador'))
                ui.button(icon='download', on_click=lambda a=a: baixar_anexo(a, p)).props('flat dense round size=sm color=indigo-7')
                if gerencia:
                    ui.button(icon='delete_outline', on_click=lambda a=a: excluir_anexo_ui(holder, a, depois)).props(
                        'flat dense round size=sm color=grey-7')
# ---------- visualizador de PDF (v0.17)
LINKS_PDF = {}  # token -> (caminho, expira_em, nome); link temporário, sem expor o nome real do arquivo
def pdf_auto():
    try:
        return bool(app.storage.user.get('pdf_auto', True))
    except Exception:  # noqa: BLE001
        return True
def definir_pdf_auto(valor):
    try:
        app.storage.user['pdf_auto'] = bool(valor)
    except Exception:  # noqa: BLE001
        pass
def link_pdf(a):
    agora = time.time()
    for k in [k for k, v in LINKS_PDF.items() if v[1] < agora]:
        LINKS_PDF.pop(k, None)
    tok = secrets.token_urlsafe(24)
    LINKS_PDF[tok] = (caminho_anexo(a), agora + 1800, a['nome'])
    return f'/anexo-ver/{tok}'
@app.get('/anexo-ver/{token}')
def servir_pdf(token: str):
    from urllib.parse import quote
    item = LINKS_PDF.get(token)
    if not item or item[1] < time.time() or not item[0].exists():
        return Response('Link expirado ou arquivo indisponível. Recarregue a ficha do candidato.', status_code=404,
                        media_type='text/plain; charset=utf-8')
    return FileResponse(item[0], media_type='application/pdf',
                        headers={'Content-Disposition': f"inline; filename*=UTF-8''{quote(item[2])}",
                                 'Cache-Control': 'no-store'})
def visualizador_pdf(p, dados_ok, st):
    if not dados_ok:
        return
    pdfs = sorted((a for a in ANEXOS if a['pessoa_id'] == p['id'] and a['nome'].lower().endswith('.pdf')),
                  key=lambda a: (a['quando'], a['id'] or 0), reverse=True)
    escolhido = next((a for a in pdfs if a['id'] == st.get('ver')), None)
    a = escolhido or (pdfs[0] if pdfs and pdf_auto() else None)
    with ui.element('div').classes('card p-4 w-full'):
        with ui.row().classes('w-full items-center no-wrap gap-2'):
            ui.icon('picture_as_pdf', color='indigo-6')
            with ui.column().classes('gap-0 flex-1 min-w-0'):
                ui.label(t('Visualizar documento')).classes('font-bold')
                if a:
                    ui.label(t('{nome} • {tipo} • enviado em {strftime}', nome=a['nome'], tipo=a['tipo'], strftime=a['quando'].strftime('%d/%m/%Y')) + ('' if escolhido else t(' • mais recente'))).classes('muted text-[12px]').style('overflow-wrap:anywhere')
            if a:
                url = link_pdf(a) if caminho_anexo(a).exists() else None
                if url:
                    ui.button(t('Abrir em nova aba'), icon='open_in_new', on_click=lambda u=url: ui.navigate.to(u, new_tab=True)).props(
                        'flat dense no-caps color=indigo-7')
                ui.button(icon='download', on_click=lambda: baixar_anexo(a, p)).props('flat dense round color=indigo-7')
        if not pdfs:
            ui.label(t('Nenhum PDF anexado. Envie o currículo em PDF no cartão “Currículo e anexos” para visualizá-lo aqui.')).classes('muted text-[13px] mt-2')
            return
        if not a:
            ui.label(t('Exibição automática desligada. Clique no ícone de olho de um PDF em “Currículo e anexos”.')).classes('muted text-[13px] mt-2')
            return
        if not url:
            ui.label(t('Arquivo não encontrado no servidor (pasta anexos).')).classes('text-[13px] mt-2').style('color:#b42318')
            return
        ui.element('iframe').props(f'src="{url}" title="Visualizador de PDF"').classes('w-full mt-2').style(
            'height:80vh;border:1px solid #e6e8f0;border-radius:8px;background:#f7f7fb')
# ---------------------------------------------------------------------
# LGPD (v0.24): exclusão a pedido do titular, anonimização por prazo e fila de exclusão de arquivos
# ---------------------------------------------------------------------
EVENTOS_ACESSO.update({'consulta_ficha': 'Consulta à ficha de candidato', 'exclusao_lgpd': 'Exclusão a pedido (LGPD)',
                       'anonimizacao_lgpd': 'Anonimização por prazo (LGPD)'})
CANAIS_PEDIDO = ['E-mail', 'Presencial', 'Telefone', 'Formulário / carta', 'Outro']
def processar_exclusao_arquivos():
    """Apaga do disco os arquivos que já saíram do banco. O que falhar continua na fila e é tentado de novo. Retorna quantos foram apagados."""
    try:
        itens = db.listar_arquivos_pendentes()
    except Exception as erro:  # noqa: BLE001
        print('Fila de exclusão de arquivos indisponível:', type(erro).__name__)
        return 0
    apagados = 0
    base = pasta_anexos()
    for it in itens:
        try:
            (base / Path(it['arquivo']).name).unlink(missing_ok=True)  # .name impede sair da pasta de anexos
            db.resolver_pendente(it['id'])
            apagados += 1
        except Exception as erro:  # noqa: BLE001
            try:
                db.falha_pendente(it['id'], f'{type(erro).__name__}: {erro}')
            except Exception:  # noqa: BLE001
                pass
    return apagados
def _limpar_memoria_pessoa(p, modo, nomes):
    """Espelha na memória do app o que o banco acabou de fazer. modo: 'exclusao' ou 'anonimizacao'."""
    pid = p['id']
    cands = candidaturas_de(pid)
    cids = {c['id'] for c in cands}
    eids = {e['id'] for e in ENTREVISTAS if e['cand_id'] in cids}
    subst = db.TXT_REMOVIDO if modo == 'exclusao' else db.TXT_ANONIMIZADO
    for h in HISTORICO:
        h['txt'] = db.ocultar_nomes(h['txt'], nomes, subst)
    for o in OBS_VAGA:
        o['texto'] = db.ocultar_nomes(o['texto'], nomes, subst)
    OBS[:] = [o for o in OBS if o['pessoa_id'] != pid]
    ANEXOS[:] = [a for a in ANEXOS if a['pessoa_id'] != pid]
    if modo == 'exclusao':
        PARECERES[:] = [x for x in PARECERES if x['entrevista_id'] not in eids]
        ENTREVISTAS[:] = [e for e in ENTREVISTAS if e['id'] not in eids]
        for cid in cids:
            PROPOSTAS.pop(cid, None)
        CANDIDATOS[:] = [c for c in CANDIDATOS if c['id'] not in cids]
    else:
        pseudo = f'Candidato anonimizado #{pid}'
        for c in cands:
            c.update(nome=pseudo, email='', tags=[], motivo_saida='', versao=c.get('versao', 1) + 1)
            if c['id'] in PROPOSTAS:
                PROPOSTAS[c['id']]['obs'] = ''
        for x in PARECERES:
            if x['entrevista_id'] in eids:
                x['fortes'] = x['atencao'] = ''
        for e in ENTREVISTAS:
            if e['id'] in eids:
                e['teams'] = ''
                e['versao'] = e.get('versao', 1) + 1
    if p in PESSOAS:
        PESSOAS.remove(p)
def dlg_exclusao_lgpd(holder, p):
    """4.4: atende pedido de exclusão do titular. Só administradores. Irreversível."""
    if negar('admin.cadastros'):
        return
    cands = candidaturas_de(p['id'])
    cids = {c['id'] for c in cands}
    n_ent = sum(1 for e in ENTREVISTAS if e['cand_id'] in cids)
    n_anx = sum(1 for a in ANEXOS if a['pessoa_id'] == p['id'])
    n_abertas = sum(1 for c in cands if cand_ativo(c) and vaga(c['vaga_id']) and em_andamento(vaga(c['vaga_id'])))
    versao_ini = p.get('versao')
    d, card = novo_dialogo(holder, t('Atender pedido de exclusão (LGPD)'), 600)
    with card:
        ui.label(t('Será apagado definitivamente: o cadastro, {n_cands} candidatura(s), {n_ent} entrevista(s) com pareceres, propostas, observações e {n_anx} arquivo(s) anexado(s). O nome também será trocado por “{TXT_REMOVIDO}” no histórico e nas observações das vagas.', n_cands=len(cands), n_ent=n_ent, n_anx=n_anx, TXT_REMOVIDO=db.TXT_REMOVIDO)).classes('text-[13px]')
        if n_abertas:
            ui.label(t('Atenção: há {n_abertas} candidatura(s) em processos ainda abertos.', n_abertas=n_abertas)).classes('text-[13px]').style('color:#b42318')
        ui.label(t('Não afeta cópias fora do portal: backups do banco e da pasta de anexos, e-mails, currículos já baixados e convites '
                 'no Outlook/Teams. Eventos futuros no Teams/Bookings entram na fila de cancelamento; eventos já realizados '
                 'precisam de revisão manual.')).classes('muted text-xs')
        dt = ui.input(t('Data do pedido'), value=hoje().isoformat()).classes('w-full').props('outlined type=date')
        canal = ui.select({x: t(x) for x in CANAIS_PEDIDO}, value=CANAIS_PEDIDO[0], label=t('Canal do pedido')).classes('w-full').props('outlined')
        obs = ui.input(t('Observação (opcional)')).classes('w-full').props('outlined maxlength=300')
        ui.label(t('Não escreva dados pessoais do candidato aqui: este registro é mantido depois da exclusão.')).classes('muted text-xs')
        conf = ui.input(t('Digite EXCLUIR para confirmar')).classes('w-full').props('outlined')
    def go():
        if negar('admin.cadastros'):
            return
        if (conf.value or '').strip().upper() != 'EXCLUIR':
            ui.notify(t('Digite EXCLUIR para confirmar.'), type='warning')
            return
        try:
            data_pedido = date.fromisoformat(dt.value)
        except (TypeError, ValueError):
            ui.notify(t('Informe a data do pedido.'), type='warning')
            return
        if data_pedido > hoje():
            ui.notify(t('A data do pedido não pode ser no futuro.'), type='warning')
            return
        if p not in PESSOAS or p.get('versao') != versao_ini:
            _avisar(t('Este cadastro foi alterado por outra pessoa. Abra a ficha de novo antes de excluir.'), 'warning')
            d.close()
            return
        u = sessao()
        nomes = [p['nome'], p['email']]
        try:
            r = db.excluir_dados_pessoa(p['id'], versao_ini, u['id'] if u else None, u['nome'] if u else '', data_pedido,
                                        canal.value, (obs.value or '').strip(), hoje())
        except db.Conflito:
            recarregar_pessoa(p)
            _avisar(MSG_CONFLITO, 'warning')
            d.close()
            return
        except ValueError as erro:
            ui.notify(str(erro), type='warning')
            return
        except Exception as erro:  # noqa: BLE001
            _avisar(t('Erro no MySQL — NADA foi apagado: {mensagem_erro}', mensagem_erro=db.mensagem_erro(erro)))
            return
        _limpar_memoria_pessoa(p, 'exclusao', nomes)
        restantes = processar_exclusao_arquivos()
        log(f"Pedido de exclusão (LGPD) atendido — registro #{r['registro']}")
        registrar_acesso('exclusao_lgpd', f"Registro LGPD #{r['registro']}")
        d.close()
        aviso = ''
        if db.contar_arquivos_pendentes():
            aviso = ' Alguns arquivos ainda não saíram do disco; o portal tentará de novo (veja Retenção e privacidade).'
        if r['externos_revisar']:
            aviso += f" {r['externos_revisar']} evento(s) passado(s) no Teams/Bookings precisam de revisão manual."
        ui.notify(t('Cadastro excluído (registro #{registro}). {externos_cancelar} cancelamento(s) de agenda na fila.{aviso}', registro=r['registro'], externos_cancelar=r['externos_cancelar'], aviso=aviso),
                  type='positive', multi_line=True)
        ui.navigate.to('/candidatos?modo=pessoas')
    botoes(d, card, t('Excluir definitivamente'), go)
    d.open()
@ui.page('/privacidade/retencao')
def pg_retencao():
    """4.3: revisão de retenção — a decisão é humana; nada é anonimizado sem confirmação."""
    if (r := guarda('admin.cadastros')) is not None:
        return r
    holder = layout('candidatos', 'Recrutamento & Seleção | Retenção e privacidade (LGPD)')
    st = dict(sel=set())
    def atualizar():
        lista.refresh()
        auxiliar.refresh()
    with titulo_secao(t('Retenção e privacidade (LGPD)'), t('Cadastros que passaram do prazo de guarda e registro dos atendimentos.')):
        ui.button(t('Voltar'), icon='arrow_back', on_click=lambda: ui.navigate.to('/candidatos?modo=pessoas')).props('flat no-caps color=indigo-7')
    try:
        meses_atual = db.retencao_meses()
    except Exception:  # noqa: BLE001
        meses_atual = db.RETENCAO_PADRAO_MESES
        ui.label(t('Não foi possível ler o prazo salvo. Informe um novo valor para corrigir.')).classes('text-negative')
    with ui.element('div').classes('card p-4 w-full mt-2'):
        with ui.row().classes('items-center gap-3'):
            campo = ui.input(t('Prazo de guarda (meses)'), value=str(meses_atual)).props('outlined dense inputmode=numeric').classes('w-48')
            def salvar_prazo():
                if negar('admin.cadastros'):
                    return
                try:
                    prazo = db.salvar_retencao_meses(campo.value)
                except ValueError as erro:
                    ui.notify(str(erro), type='warning')
                    return
                except Exception as erro:  # noqa: BLE001
                    _avisar(t('Não foi possível gravar o prazo: {mensagem_erro}', mensagem_erro=db.mensagem_erro(erro)))
                    return
                campo.value = str(prazo)
                log(f'Prazo de guarda de candidatos alterado para {prazo} meses')
                ui.notify(t('Prazo salvo. Nenhum cadastro foi alterado.'), type='positive')
                st['sel'].clear()
                atualizar()
            ui.button(t('Salvar prazo'), on_click=salvar_prazo).props('no-caps unelevated color=indigo-7')
        ui.label(t('Entram na lista cadastros em que todas as candidaturas estão reprovadas, desistentes ou em vaga cancelada/concluída '
                 '(sem ninguém contratado), ou que nunca tiveram candidatura. A data de referência é a última movimentação registrada.')
                 ).classes('muted text-xs mt-1')
    def dlg_anonimizar():
        if negar('admin.cadastros'):
            return
        ids = sorted(st['sel'])
        if not ids:
            ui.notify(t('Selecione ao menos um cadastro.'), type='warning')
            return
        d, card = novo_dialogo(holder, t('Anonimizar {n_ids} cadastro(s)', n_ids=len(ids)), 560)
        with card:
            ui.label(t('Nome, e-mail, telefone, LinkedIn, resumo, competências, observações, anexos e textos de pareceres serão apagados '
                     'e o nome trocado por um código, também no histórico. As candidaturas continuam nos relatórios sem identificar a pessoa. '
                     'Não há como desfazer.')).classes('text-[13px]')
            ui.label(t('Cópias fora do portal (backups, e-mails, convites já realizados) não são afetadas.')).classes('muted text-xs')
            obs = ui.input(t('Observação (opcional, sem dados pessoais)')).classes('w-full').props('outlined maxlength=300')
            conf = ui.input(t('Digite ANONIMIZAR para confirmar')).classes('w-full').props('outlined')
        def go():
            if negar('admin.cadastros'):
                return
            if (conf.value or '').strip().upper() != 'ANONIMIZAR':
                ui.notify(t('Digite ANONIMIZAR para confirmar.'), type='warning')
                return
            u = sessao()
            try:
                meses = db.retencao_meses()
                contratado = next(i for i, c in enumerate(COLUNAS) if c[0] == 'Contratado')
            except Exception as erro:  # noqa: BLE001
                _avisar(t('Não foi possível ler o prazo: {mensagem_erro}', mensagem_erro=db.mensagem_erro(erro)))
                return
            feitos, recusados = [], []
            for pid in ids:
                p = pessoa(pid)
                if not p:
                    recusados.append('cadastro não encontrado')
                    continue
                nomes = [p['nome'], p['email']]
                try:
                    rr = db.anonimizar_pessoa(pid, meses, contratado, E_CONCLUIDA, hoje(), u['id'] if u else None,
                                              u['nome'] if u else '', (obs.value or '').strip())
                except ValueError as erro:
                    recusados.append(str(erro))
                    continue
                except Exception as erro:  # noqa: BLE001
                    recusados.append(db.mensagem_erro(erro))
                    continue
                _limpar_memoria_pessoa(p, 'anonimizacao', nomes)
                feitos.append(rr['registro'])
            processar_exclusao_arquivos()
            if feitos:
                log(f"Anonimização por prazo de guarda: {len(feitos)} cadastro(s) — registros LGPD "
                    f"#{', #'.join(str(x) for x in feitos)}")
                registrar_acesso('anonimizacao_lgpd', f'{len(feitos)} cadastro(s)')
            d.close()
            st['sel'].clear()
            if feitos:
                ui.notify(t('{n_feitos} cadastro(s) anonimizado(s).', n_feitos=len(feitos)), type='positive')
            if recusados:
                ui.notify(t('{n_recusados} não foram anonimizados: ', n_recusados=len(recusados)) + '; '.join(sorted(set(recusados))), type='warning', multi_line=True)
            atualizar()
        botoes(d, card, t('Anonimizar'), go)
        d.open()
    @ui.refreshable
    def lista():
        try:
            contratado = next(i for i, c in enumerate(COLUNAS) if c[0] == 'Contratado')
            prazo, linhas = db.consultar_retencao(contratado, E_CONCLUIDA, hoje(), 50)
        except Exception as erro:  # noqa: BLE001
            with ui.element('div').classes('card p-4 w-full mt-3'):
                ui.label(t('Não foi possível carregar a lista: {mensagem_erro}', mensagem_erro=db.mensagem_erro(erro))).classes('text-negative')
            return
        linhas = [x for x in linhas if pessoa(x[0])]
        with ui.element('div').classes('card p-4 w-full mt-3'):
            with ui.row().classes('w-full items-center'):
                ui.label(t('Cadastros para revisão ({n_linhas})', n_linhas=len(linhas))).classes('font-bold')
                ui.label(t('prazo: {prazo} meses', prazo=prazo)).classes('muted text-xs')
                ui.space()
                ui.button(t('Anonimizar selecionados'), icon='shield', on_click=dlg_anonimizar).props('no-caps unelevated color=indigo-7')
            if not linhas:
                vazio(t('Nenhum cadastro passou do prazo de guarda.'))
            for pid, _nome, n_cands, ref in linhas:
                p = pessoa(pid)
                with ui.row().classes('w-full items-center no-wrap gap-3 py-1').style('border-bottom:1px solid #f0f1f6'):
                    def marcar(e, pid=pid):
                        (st['sel'].add if e.value else st['sel'].discard)(pid)
                    ui.checkbox(value=pid in st['sel'], on_change=marcar).props('dense color=indigo-7')
                    ui.link(p['nome'], f'/candidato/{pid}').classes('text-[14px]')
                    ui.label((t('Sem candidaturas') if not n_cands else t('{n_cands} candidatura(s) encerrada(s)', n_cands=n_cands))).classes('muted text-[12px]')
                    ui.space()
                    ui.label(t('Última movimentação: {fmt}', fmt=fmt(ref))).classes('muted text-[12px]')
            if len(linhas) >= 50:
                ui.label(t('Mostrando os 50 mais antigos. Após anonimizar, a lista é recalculada.')).classes('muted text-xs mt-2')
    lista()
    @ui.refreshable
    def auxiliar():
        try:
            pend = db.contar_arquivos_pendentes()
            regs = db.listar_registros_lgpd(100)
        except Exception as erro:  # noqa: BLE001
            ui.label(t('Não foi possível carregar o registro de atendimentos: {mensagem_erro}', mensagem_erro=db.mensagem_erro(erro))).classes('text-negative')
            return
        with ui.element('div').classes('card p-4 w-full mt-3'):
            with ui.row().classes('items-center gap-3'):
                ui.label(t('Arquivos aguardando exclusão do disco: {pend}', pend=pend)).classes('font-bold')
                def tentar_agora():
                    n = processar_exclusao_arquivos()
                    ui.notify(t('{n} arquivo(s) apagado(s).', n=n), type='positive' if n else 'info')
                    atualizar()
                if pend:
                    ui.button(t('Tentar agora'), icon='refresh', on_click=tentar_agora).props('no-caps outline dense color=indigo-7')
            if pend:
                ui.label(t('São arquivos já removidos do cadastro que ainda não puderam ser apagados da pasta de anexos '
                         '(ex.: arquivo em uso). O portal tenta de novo a cada 10 minutos.')).classes('muted text-xs')
        with ui.element('div').classes('card p-4 w-full mt-3'):
            ui.label(t('Registro de atendimentos ({n_regs})', n_regs=len(regs))).classes('font-bold')
            ui.label(t('Mantido sem dados pessoais do titular. O número do cadastro permite refazer a exclusão caso um backup antigo seja restaurado.')
                     ).classes('muted text-xs')
            if not regs:
                ui.label(t('Nenhum atendimento registrado.')).classes('muted text-sm mt-1')
            for x in regs:
                tipo = t('Exclusão a pedido') if x['tipo'] == 'exclusao' else t('Anonimização por prazo')
                ped = t(' • pedido em {data}', data=fmt(x['data_pedido'])) if x['data_pedido'] else ''
                ext = ''
                if x['ext_cancelar'] or x['ext_revisar']:
                    ext = t(' • agenda: {c} cancelar, {r} revisar', c=x['ext_cancelar'], r=x['ext_revisar'])
                with ui.column().classes('w-full gap-0 py-1').style('border-bottom:1px solid #f0f1f6'):
                    ui.label(t('#{id} • {strftime} • {tipo} • cadastro nº {pessoa_ref}', id=x['id'], strftime=x['quando'].strftime('%d/%m/%Y %H:%M'), tipo=tipo, pessoa_ref=x['pessoa_ref'])).classes('text-[13px] font-semibold')
                    ui.label(t('{v} • {v2}{ped} • {candidaturas} candidatura(s), {entrevistas} entrevista(s), {anexos} anexo(s){ext}', v=x['responsavel'] or '—', v2=x['canal'] or '—', ped=ped, candidaturas=x['candidaturas'], entrevistas=x['entrevistas'], anexos=x['anexos'], ext=ext) + (f" • {x['observacao']}" if x['observacao'] else '')).classes('muted text-[12px]')
    auxiliar()
@ui.page('/candidato/{pid}')
def pg_candidato(pid: int):
    if (r := guarda(None)) is not None:
        return r
    holder = layout('candidatos', 'Recrutamento & Seleção | Ficha do candidato')
    st = dict(ver=None)  # anexo escolhido para o visualizador (None = automático)
    _p0 = pessoa(pid)
    if _p0 and pessoa_visivel(_p0) and dados_pessoa_ok(_p0):
        registrar_acesso('consulta_ficha', f'Ficha do candidato #{pid}')  # só o número: não identifica a pessoa depois de uma exclusão
    def atualizar(_=None):
        corpo.refresh()
    @ui.refreshable
    def corpo():
        ui.label(t('← Voltar para Candidatos')).classes('link').on('click', lambda: ui.navigate.to('/candidatos?modo=pessoas'))
        p = pessoa(pid)
        if not p or not pessoa_visivel(p):
            with ui.element('div').classes('card w-full'):
                vazio(t('Candidato não encontrado ou fora do seu acesso.'))
            return
        u = sessao()
        cs = sorted((c for c in candidaturas_de(p['id']) if vaga_visivel(c['vaga_id'])),
                    key=lambda c: (c['data'] or date.min, c['id'] or 0), reverse=True)
        ids_c = {c['id'] for c in cs}
        ents = sorted((e for e in ENTREVISTAS if e['cand_id'] in ids_c), key=lambda e: (e['data'], e['inicio']), reverse=True)
        obs = [o for o in OBS if o['pessoa_id'] == p['id'] and (not o.get('cand_id') or o['cand_id'] in ids_c)]
        gerencia = pode('cand.gerenciar')
        dados_ok = dados_pessoa_ok(p)
        h = hoje()
        # ---------- cabeçalho
        with ui.element('div').classes('card p-5 w-full'):
            with ui.row().classes('w-full items-center no-wrap gap-4'):
                ui.label(iniciais(p['nome'])).classes('av').style(
                    f"background:{cor_av(p['nome'])};width:56px;height:56px;font-size:20px")
                with ui.column().classes('gap-0 flex-1 min-w-0'):
                    ui.label(p['nome']).classes('text-[24px] font-bold leading-tight')
                    contatos = [email_pessoa(p)] + ([p['telefone']] if dados_ok and p['telefone'] else [])
                    ui.label('  •  '.join(contatos)).classes('muted text-[13px]')
                    if dados_ok and p['linkedin']:
                        url = p['linkedin'] if p['linkedin'].startswith('http') else 'https://' + p['linkedin']
                        ui.link(p['linkedin'], url, new_tab=True).classes('text-[13px]')
                    if p['tags']:
                        with ui.row().classes('gap-0'):
                            for tg in p['tags']:
                                ui.label(tg).classes('tag')
                    if dados_ok and p.get('indicado'):  # v0.30
                        dp = depto(p.get('indicacao_depto')) if p.get('indicacao_depto') else None
                        partes = [p.get('indicacao_nome') or t('colaborador não informado')]
                        if p.get('indicacao_depto'):
                            partes.append(dp['nome'] if dp else p['indicacao_depto'])
                        if p.get('indicacao_email'):
                            partes.append(p['indicacao_email'])
                        with ui.row().classes('items-center gap-1 mt-1 no-wrap'):
                            ui.icon('handshake', size='16px').classes('text-indigo-7')
                            ui.label(t('Indicado por ') + '  •  '.join(partes)).classes('text-[13px]')
                        if p.get('indicacao_notas'):
                            ui.label(p['indicacao_notas']).classes('muted text-xs whitespace-pre-line')
                    ui.label(t('Cadastrado em {fmt} • {n_cs} candidatura(s)', fmt=fmt(p['criado_em']), n_cs=len(cs))).classes('muted text-xs mt-1')
                if gerencia:
                    ui.button(t('Incluir em vaga'), icon='person_add',
                              on_click=lambda: dlg_selecionar_cand(holder, atualizar, None, p['id'])).props('no-caps unelevated color=indigo-7')
                    ui.button(t('Editar dados'), icon='edit', on_click=lambda: dlg_pessoa(holder, p, atualizar)).props('no-caps outline color=indigo-7')
                    with ui.button(icon='more_horiz').props('flat dense round'):
                        with ui.menu():
                            ui.menu_item(t('Excluir cadastro'), lambda: excluir_pessoa_ui(holder, p))
                            if pode('admin.cadastros'):
                                ui.menu_item(t('Atender pedido de exclusão (LGPD)'), lambda: dlg_exclusao_lgpd(holder, p))
            if p['resumo']:
                ui.label(p['resumo']).classes('text-[13px] mt-3 p-3 rounded whitespace-pre-line').style('background:#f7f7fb')
        with ui.element('div').classes('w-full grid gap-4 grid-cols-1 xl:grid-cols-[minmax(0,1fr)_380px]'):
            with ui.column().classes('min-w-0 gap-4'):
                # ---------- candidaturas
                with ui.element('div').classes('card p-4 w-full'):
                    ui.label(t('Candidaturas ({n_cs})', n_cs=len(cs))).classes('font-bold')
                    if not cs:
                        ui.label(t('Nenhuma candidatura. Use “Incluir em vaga” para colocar esta pessoa em um processo.')).classes('muted text-[13px] mt-1')
                    for c in cs:
                        v = vaga(c['vaga_id'])
                        with ui.row().classes('w-full items-center no-wrap gap-3 py-2').style('border-bottom:1px solid #f0f1f6'):
                            ui.icon(ICONES.get(v['area'], 'work_outline')).classes('text-[#45435e]')
                            with ui.column().classes('gap-0 flex-1 min-w-0'):
                                lbl = ui.label(f"{v['titulo']} • {v['area']}").classes('font-semibold text-[14px]')
                                if v['etapa'] in RECRUTAMENTO and not cancelada(v):
                                    lbl.classes('link').on('click', lambda v=v: ui.navigate.to(f"/ats?vaga_id={v['id']}"))
                                ui.label(t('{codigo} • Vaga em: {v} • Atualizado em {fmt}', codigo=codigo(v), v=t(ETAPAS[v['etapa'] - 1]), fmt=fmt(c['data']))).classes('muted text-[11px]')
                                if c.get('motivo_saida'):
                                    ui.label(t('Motivo: {motivo_saida}', motivo_saida=c['motivo_saida'])).classes('muted text-[11px]')
                            ui.label(t(COLUNAS[c['col']][0])).classes('pill').style(f"background:{COLUNAS[c['col']][1]};color:#1f1d3a")
                            status_pill_cand(c)
                            sit_pill(v)
                            with ui.button(icon='more_horiz').props('flat dense round'):
                                menu_candidato(holder, c, atualizar, ficha=True)
                # ---------- entrevistas
                with ui.element('div').classes('card p-4 w-full'):
                    ui.label(t('Entrevistas ({n_ents})', n_ents=len(ents))).classes('font-bold')
                    if not ents:
                        ui.label(t('Nenhuma entrevista registrada.')).classes('muted text-[13px] mt-1')
                    for e in ents:
                        c = cand(e['cand_id'])
                        v = vaga(c['vaga_id']) if c else None
                        with ui.row().classes('w-full items-center no-wrap gap-3 py-2' + (' opacity-60' if e['data'] < h else '')).style(
                                'border-bottom:1px solid #f0f1f6'):
                            with ui.column().classes('items-center gap-0 rounded-md px-2 py-1').style('background:#eef0f7'):
                                ui.label(t(DIAS[e['data'].weekday()])).classes('muted text-[11px]')
                                ui.label(str(e['data'].day)).classes('text-[18px] font-bold leading-tight')
                                ui.label(t(MESES[e['data'].month - 1])).classes('muted text-[11px]')
                            with ui.column().classes('gap-0 flex-1 min-w-0'):
                                ui.label(f"{t(e['tipo'])} • {e['inicio']} – {e['fim']}").classes('font-semibold text-[13px]')
                                ui.label(f"{v['titulo'] if v else '—'} • {fmt(e['data'])}").classes('muted text-[11px]')
                                if e.get('entrevistadores'):
                                    ui.label(t('Entrevistadores: ') + ', '.join(nomes_entrevistadores(e))).classes('muted text-[11px]')
                                resumo_pareceres(e)
                            if not ja_ocorreu(e):
                                ui.button(t('Entrar no Teams'), on_click=lambda e=e: entrar_teams(e)).props('no-caps outline dense color=indigo-7')
                            elif pode_parecer(e):
                                ui.button(t('Parecer'), icon='rate_review', on_click=lambda e=e: dlg_parecer(holder, e, atualizar)).props(
                                    'no-caps outline dense color=indigo-7')
                # ---------- histórico
                ids_v = {c['vaga_id'] for c in cs}
                hist = [x for x in HISTORICO if (x['vaga_id'] in ids_v or x['vaga_id'] is None) and p['nome'] in x['txt']][:30]
                with ui.element('div').classes('card p-4 w-full'):
                    ui.label(t('Histórico')).classes('font-bold')
                    if not hist:
                        ui.label(t('Nenhum registro.')).classes('muted text-[13px] mt-1')
                    for x in hist:
                        ui.label(f"{x['quando'].strftime('%d/%m/%Y %H:%M')} — {x['txt']}").classes('text-[13px] mt-1')
                visualizador_pdf(p, dados_ok, st)
            # ---------- observações
            with ui.column().classes('gap-4 w-full'):
                card_anexos(holder, p, gerencia, dados_ok, atualizar, st)
                with ui.element('div').classes('card p-4 w-full'):
                    ui.label(t('Observações da equipe ({n_obs})', n_obs=len(obs))).classes('font-bold')
                    if gerencia:
                        txt = ui.textarea(placeholder=t('Escreva uma observação para a equipe...')).classes('w-full mt-2').props(
                            'outlined autogrow maxlength=2000')
                        ref = ui.select({None: t('Geral (sobre a pessoa)'), **{c['id']: vaga(c['vaga_id'])['titulo'] for c in cs}},
                                        value=None, label=t('Referente a')).classes('w-full').props('outlined dense')
                        def add():
                            if adicionar_obs(p, txt.value, ref.value):
                                ui.notify(t('Observação registrada.'), type='positive')
                                atualizar()
                        ui.button(t('Adicionar observação'), icon='add_comment', on_click=add).props(
                            'no-caps unelevated color=indigo-7').classes('w-full')
                    if not obs:
                        ui.label(t('Nenhuma observação.')).classes('muted text-[13px] mt-2')
                    for o in obs:
                        with ui.column().classes('w-full gap-0 p-2 rounded mt-2').style('background:#f7f7fb'):
                            with ui.row().classes('w-full items-center no-wrap'):
                                ui.label(f"{o['autor'] or '—'} • {o['quando'].strftime('%d/%m/%Y %H:%M')}").classes('muted text-[11px] flex-1')
                                if (u and o['autor'] == u['nome']) or pode('admin.cadastros'):
                                    ui.button(icon='delete_outline', on_click=lambda o=o: excluir_obs_ui(holder, o, atualizar)).props(
                                        'flat dense round size=sm color=grey-7')
                            cv = cand(o['cand_id']) if o.get('cand_id') else None
                            if cv and vaga(cv['vaga_id']):
                                ui.label(t('Sobre: {titulo}', titulo=vaga(cv['vaga_id'])['titulo'])).classes('text-[11px]').style('color:#2f6fde')
                            ui.label(o['texto']).classes('text-[13px] whitespace-pre-line')
    with ui.column().classes('w-full gap-4'):
        corpo()
 