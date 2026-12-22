"""Central de RH v0.22 — NiceGUI + MySQL.
Páginas
  /              Visão geral (Gestão de vagas)
  /solicitacoes  Solicitações de vaga (registro das requisições já aprovadas no Approvals)
  /ats           Vagas em andamento (Painel de recrutamento / Kanban)
  /candidatos    Candidatos
  /entrevistas   Entrevistas
  /aprovacoes    Controle das aprovações da contratação (a aprovação oficial é no Approvals)
  /relatorios    Relatórios
  /cadastros     Usuários, cargos, departamentos e permissões
Cada alteração grava somente o registro afetado, com controle de versão.
v0.13: vaga ativa / em espera / cancelada e candidato ativo / reprovado / desistente.
Executar:                    python central_rh_v13.py
Carregar dados de exemplo:   python central_rh_v13.py --exemplo   (só com o banco vazio)
"""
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
# Estilo
# =====================================================================
CSS = '''
<style>
body{background:#f5f6fb;color:#1f1d3a;font-family:"Segoe UI",system-ui,sans-serif}
.card{background:#fff;border:1px solid #e6e8f0;border-radius:12px}
.muted{color:#6b6a85}
.link{color:#4f46e5;cursor:pointer;font-size:13px}
.link:hover{text-decoration:underline}
.pill{display:inline-flex;align-items:center;gap:6px;padding:2px 8px;border-radius:4px;font-size:12px;white-space:nowrap}
.dot{width:8px;height:8px;border-radius:50%;display:inline-block}
.icbox{width:46px;height:46px;border-radius:10px;display:grid;place-items:center;flex-shrink:0}
.num{width:38px;height:38px;border-radius:50%;display:grid;place-items:center;font-weight:600}
.th{font-size:12px;font-weight:600;background:#f7f7fb;padding:10px;color:#45435e}
.td{padding:10px;font-size:14px;border-bottom:1px solid #f0f1f6;display:flex;align-items:center}
.rowsel .td{background:#f1f0fd}
.row-hover:hover .td{background:#f8f8fd}
.tag{background:#eef0f7;border-radius:4px;padding:2px 8px;font-size:12px;margin:4px 4px 0 0;display:inline-block}
.av{width:34px;height:34px;border-radius:50%;color:#fff;display:grid;place-items:center;font-weight:600;font-size:13px;flex-shrink:0}
.kcol{background:#f3f4f9;border-radius:10px;padding:8px;min-height:440px;transition:background .15s}
.kcol:hover{background:#eceefa}
.kcard{cursor:grab}
.kcard:active{cursor:grabbing}
.nav-item{display:flex;align-items:center;gap:12px;height:42px;padding:0 10px 0 12px;margin:2px 4px;border-radius:8px;color:#1f1d3a;cursor:pointer;border-left:3px solid transparent;transition:background .12s}
.nav-item:hover{background:#f5f4fe}
.nav-ic{font-size:20px;width:22px;min-width:22px;color:#6b6a85}
.nav-lbl{font-size:14px;line-height:1.2;flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.nav-item{box-sizing:border-box;min-width:0}
.q-drawer .q-scrollarea__container{overflow-x:hidden!important}
.q-drawer .q-scrollarea__content{width:100%!important;max-width:100%!important}
.sub-badge{flex-shrink:0;background:#eef0f7;color:#45435e;font-size:11px;font-weight:600;min-width:22px;height:20px;padding:0 6px;border-radius:10px;display:grid;place-items:center;line-height:1}
.nav-badge{flex-shrink:0;background:#e53935;color:#fff;font-size:11px;font-weight:600;min-width:22px;height:20px;padding:0 6px;border-radius:10px;display:grid;place-items:center;line-height:1}
.nav-on{background:#eef0ff!important;color:#4f46e5!important;font-weight:600;border-left-color:#4f46e5}
.nav-on .nav-ic{color:#4f46e5}
.nav-sec{font-size:11px;font-weight:600;letter-spacing:.06em;color:#8a89a3;padding:14px 16px 4px}
.kpi-on{outline:2px solid #4f46e5;outline-offset:-2px}
.kpi{transition:box-shadow .15s,transform .15s;cursor:pointer}
.kpi:hover{box-shadow:0 4px 14px rgba(79,70,229,.10);transform:translateY(-1px)}
.etapa-btn{border-radius:10px;cursor:pointer;padding:6px 2px}
.etapa-btn:hover{background:#f5f4fe}
.barra{height:10px;border-radius:5px;background:#6366f1}
</style>
'''
# =====================================================================
# Constantes do processo (a requisição chega aprovada pelo Approvals)
# =====================================================================
ETAPAS = ['Solicitação recebida', 'Validação RH', 'Alinhamento e abertura',
          'Seleção e entrevistas', 'Proposta e aprovações', 'Contratação']
E_RECEBIDA, E_VALIDACAO, E_ABERTURA, E_SELECAO, E_PROPOSTA, E_CONCLUIDA = 1, 2, 3, 4, 5, 6
N_ETAPAS = len(ETAPAS)
RECRUTAMENTO = (E_ABERTURA, E_SELECAO, E_PROPOSTA)  # etapas exibidas no painel de recrutamento
COR_SOLIC, COR_RECR, COR_APROV, COR_CONC = '#7c3aed', '#2f6fde', '#c26c00', '#1f9d55'
COR_ETAPA = [('#ece6fe', COR_SOLIC), ('#ece6fe', COR_SOLIC), ('#e3edfd', COR_RECR),
             ('#e3edfd', COR_RECR), ('#fdf0dc', COR_APROV), ('#e3f6ea', COR_CONC)]
NUM_COR = COR_ETAPA
# Situação da vaga (independente da etapa) e status do candidato (independente da coluna)
SIT_ATIVA, SIT_ESPERA, SIT_CANCELADA = 'ativa', 'em_espera', 'cancelada'
SITUACOES = {SIT_ATIVA: 'Ativa', SIT_ESPERA: 'Em espera', SIT_CANCELADA: 'Cancelada'}
COR_SIT = {SIT_ESPERA: ('#fff4d6', '#9a6700', 'pause_circle'), SIT_CANCELADA: ('#fde8e8', '#b42318', 'cancel')}
ST_ATIVO, ST_REPROVADO, ST_DESISTENTE = 'ativo', 'reprovado', 'desistente'
STATUS_CAND = {ST_ATIVO: 'Ativo', ST_REPROVADO: 'Reprovado', ST_DESISTENTE: 'Desistente'}
COR_ST = {ST_REPROVADO: ('#fde8e8', '#b42318'), ST_DESISTENTE: ('#eef0f7', '#45435e')}
FILTROS_VAGA = ['Em andamento', 'Em espera', 'Canceladas', 'Concluídas', 'Todas']
ACAO = ['Analisar solicitação', 'Validar escopo', 'Publicar vaga', 'Conduzir seleção',
        'Acompanhar aprovações', 'Concluído']
CHECK = ['Requisição aprovada no Approvals', 'Descrição anexada', 'Perfil e remuneração validados',
         'Alinhamento com o gestor', 'Vaga publicada']
COLUNAS = [('Inscritos', '#e9ebf3'), ('Triagem RH', '#e1eafb'), ('Entrevista gestor', '#ebe6fb'),
           ('Proposta', '#e1f4e8'), ('Contratado', '#d8f1e1')]
COL_PROPOSTA, COL_CONTRATADO = 3, 4
CORES_AV = ['#d6538a', '#7c5cd6', '#e05a4f', '#2aa37a', '#3b82f6', '#e2a33b', '#0ea5a5', '#8b5cf6']
RESPONSAVEIS = []  # nomes dos usuários que podem conduzir vagas (filtros e relatórios)
RESP_USUARIOS = []  # os mesmos usuários (dicts), para os selects com id
USUARIOS, CARGOS = [], []
PERFIS_DB, PERMISSOES_DB, MATRIZ = [], [], {}  # carregados do MySQL (perfis, permissoes, perfil_permissoes)
DEPTOS = []  # carregados do MySQL (departamentos)
PARAM = {}  # carregados do MySQL (parametros): presidente_nome, presidente_email, depto_rh
ALCANCES = {None: '—', 'restrito': 'Restrito', 'total': 'Total'}
AREAS = []  # códigos dos departamentos ativos
MOTIVOS = ['Aumento de quadro', 'Substituição', 'Nova posição', 'Temporária']
TIPOS_ENT = ['Bate-papo com RH', 'Entrevista com gestor', 'Entrevista técnica', 'Entrevista final']
ICONES = {'FSD': 'work_outline', 'TI': 'computer', 'HR&GA': 'school', 'LGD': 'local_shipping',
          'COR': 'gavel', 'MSD': 'campaign', 'RCD': 'inventory_2', 'EPD': 'bolt', 'MRD': 'factory',
          'BDD/UID': 'insights', 'TESTE': 'science'}
DIAS = ['SEG', 'TER', 'QUA', 'QUI', 'SEX', 'SÁB', 'DOM']
MESES = ['JAN', 'FEV', 'MAR', 'ABR', 'MAI', 'JUN', 'JUL', 'AGO', 'SET', 'OUT', 'NOV', 'DEZ']
MENU = [  # (chave, ícone, rótulo, rota, seção) — na ordem do processo
    ('inicio', 'space_dashboard', 'Minha área', '/inicio', None),
    ('geral', 'home', 'Visão geral', '/', None),
    ('solicitacoes', 'assignment', 'Solicitações de vaga', '/solicitacoes', 'ABERTURA DE VAGAS'),
    ('andamento', 'work_outline', 'Vagas em andamento', '/ats', 'RECRUTAMENTO'),
    ('candidatos', 'people_outline', 'Candidatos', '/candidatos', None),
    ('entrevistas', 'event', 'Entrevistas', '/entrevistas', None),
    ('aprovacoes', 'fact_check', 'Aprovações da contratação', '/aprovacoes', None),
    ('relatorios', 'bar_chart', 'Relatórios', '/relatorios', 'ANÁLISE'),
    ('cadastros', 'manage_accounts', 'Cadastros', '/cadastros', 'ADMINISTRAÇÃO'),
    ('acessos', 'policy', 'Registro de acessos', '/acessos', None),
]
ROTULO = {m[0]: m[2] for m in MENU}
AVISO_APROV = ('Controle interno do RH: a aprovação oficial acontece no Approvals. '
               'Registre aqui somente o que já foi aprovado lá.')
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
# =====================================================================
# Departamentos e aprovadores (controle da contratação)
# =====================================================================
def depto(codigo):
    return next((d for d in DEPTOS if d['codigo'] == codigo), None)
def atualizar_areas():
    AREAS[:] = [d['codigo'] for d in DEPTOS if d['ativo']]
def aprovadores(v):
    """Ordem do controle de aprovações da contratação (oficial no Approvals)."""
    cod_rh = PARAM.get('depto_rh') or 'HR&GA'
    rh, dp = depto(cod_rh) or {}, depto(v['area']) or {}
    return [('RH - Responsável', v['responsavel'] or 'RH - Responsável Vaga'),
            ('RH - Diretor', rh.get('diretor') or f'Diretor {cod_rh}'),
            ('RH - MD', rh.get('md') or f'MD {cod_rh}'),
            ('Depto. requisitante - Diretor', dp.get('diretor') or f"Diretor {v['area']}"),
            ('Depto. requisitante - MD', dp.get('md') or f"MD {v['area']}"),
            ('Presidente', PARAM.get('presidente_nome') or 'Presidente')]
def montar_aprovacoes(v):
    v['aprovacoes'] = [dict(papel=p, pessoa=s, ok=False, data=None) for p, s in aprovadores(v)]
def sincronizar_pendentes(v):
    """Atualiza os nomes das aprovações ainda pendentes (ex.: diretor trocado no cadastro). True se mudou."""
    mudou = False
    for a, (papel, pessoa) in zip(v['aprovacoes'], aprovadores(v)):
        if not a['ok'] and a['papel'] == papel and a['pessoa'] != pessoa:
            a['pessoa'] = pessoa
            mudou = True
    return mudou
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
# =====================================================================
# Gravação por registro — com detecção de conflito
# =====================================================================
MSG_CONFLITO = ('Outra pessoa alterou este registro enquanto você trabalhava. '
                'Nada foi sobrescrito: os dados atuais foram recarregados. Revise e tente novamente.')
def _avisar(msg, tipo='negative'):
    print(msg)
    try:
        ui.notify(msg, type=tipo, multi_line=True)
    except Exception:  # noqa: BLE001 — fora de uma página
        pass
def _tabela(tipo):
    return {'vaga': (VAGAS, db.salvar_vaga, db.ler_vaga),
            'cand': (CANDIDATOS, db.salvar_candidato, db.ler_candidato),
            'ent': (ENTREVISTAS, db.salvar_entrevista, db.ler_entrevista)}[tipo]
def recarregar(tipo, reg):
    """Substitui o registro em memória pelo que está no MySQL (ou o remove, se foi excluído)."""
    lista, _, ler = _tabela(tipo)
    if not reg.get('id'):
        return
    try:
        atual = ler(reg['id'])
    except Exception as erro:  # noqa: BLE001
        print('Erro ao recarregar do MySQL:', erro)
        return
    if atual is None:
        if reg in lista:
            lista.remove(reg)
        if tipo == 'cand':
            ENTREVISTAS[:] = [e for e in ENTREVISTAS if e['cand_id'] != reg['id']]
    else:
        reg.clear()
        reg.update(atual)
def gravar(tipo, reg):
    """Grava UM registro ('vaga', 'cand' ou 'ent'). True = gravado. Em conflito/erro, recarrega e avisa."""
    _, salvar, _ = _tabela(tipo)
    try:
        salvar(reg)
        return True
    except db.Conflito:
        recarregar(tipo, reg)
        _avisar(MSG_CONFLITO, 'warning')
    except Exception as erro:  # noqa: BLE001
        recarregar(tipo, reg)
        _avisar(f'Erro ao salvar no MySQL — a alteração NÃO foi gravada: {db.mensagem_erro(erro)}')
    return False
def excluir(tipo, reg):
    """Exclui um candidato ('cand', com as entrevistas) ou uma entrevista ('ent'). True = excluído."""
    try:
        (db.excluir_candidato if tipo == 'cand' else db.excluir_entrevista)(reg)
        return True
    except db.Conflito:
        recarregar(tipo, reg)
        _avisar(MSG_CONFLITO, 'warning')
    except Exception as erro:  # noqa: BLE001
        _avisar(f'Erro ao excluir no MySQL — nada foi alterado: {db.mensagem_erro(erro)}')
    return False
def desatualizado(reg, lista, versao_ini):
    """Para formulários: True se o registro mudou (ou sumiu) desde que o formulário foi aberto."""
    if reg not in lista or reg.get('versao') != versao_ini:
        _avisar('Outra pessoa salvou alterações neste registro depois que você abriu o formulário. '
                'Nada foi gravado. Abra o formulário novamente para ver a versão atual.', 'warning')
        return True
    return False
# =====================================================================
# Regras de negócio (sem interface)
# =====================================================================
def vaga(vid):
    return next((v for v in VAGAS if v['id'] == vid), None)
def cand(cid):
    return next((c for c in CANDIDATOS if c['id'] == cid), None)
def pessoa(pid):
    return next((p for p in PESSOAS if p['id'] == pid), None)
def candidaturas_de(pid):
    return [c for c in CANDIDATOS if c.get('pessoa_id') == pid]
def pessoa_visivel(p):
    """RH (todas as vagas) vê o cadastro inteiro; perfis por departamento, só quem tem candidatura nas suas vagas."""
    u = sessao()
    if not u:
        return False
    if not escopo_depto(u):
        return True
    ids = {v['id'] for v in VG()}
    return any(c['vaga_id'] in ids for c in candidaturas_de(p['id']))
def PS():
    return [p for p in PESSOAS if pessoa_visivel(p)]
def dados_pessoa_ok(p):
    cs = candidaturas_de(p['id'])
    return any(pode('cand.dados', vaga(c['vaga_id'])) for c in cs) if cs else pode('cand.dados')
def email_pessoa(p):
    if not dados_pessoa_ok(p):
        return '•••• (oculto para o seu perfil)'
    return p['email'] or 'sem e-mail'
def pessoa_por_email(email):
    m = (email or '').strip().lower()
    return next((p for p in PESSOAS if m and (p['email'] or '').lower() == m), None)
def ultima_candidatura(p):
    cs = sorted(candidaturas_de(p['id']), key=lambda c: (c['data'] or date.min, c['id'] or 0))
    return cs[-1] if cs else None
def sincronizar_candidaturas(p):
    """Depois de salvar a pessoa: copia nome/e-mail/competências para as candidaturas em memória."""
    for c in candidaturas_de(p['id']):
        c.update(nome=p['nome'], email=p['email'], tags=list(p['tags']))
        c['versao'] = c.get('versao', 1) + 1
def recarregar_pessoa(p):
    try:
        atual = db.ler_pessoa(p['id'])
    except Exception as erro:  # noqa: BLE001
        print('Erro ao recarregar do MySQL:', erro)
        return
    if atual is None:
        if p in PESSOAS:
            PESSOAS.remove(p)
    else:
        p.clear()
        p.update(atual)
def abrir_ficha(c):
    if c.get('pessoa_id'):
        ui.navigate.to(f"/candidato/{c['pessoa_id']}")
    else:
        ui.notify('Candidato sem cadastro único. Rode a migração 0009 (alembic upgrade head).', type='warning')
def usuario(uid):
    return next((u for u in USUARIOS if u['id'] == uid), None)
def log(txt, vaga_id=None):
    """Registra no histórico (memória + MySQL). Não grava outros dados."""
    u = sessao()
    if u:
        txt = f"{txt} — por {u['nome']}"
    h = dict(quando=datetime.now().replace(microsecond=0), vaga_id=vaga_id, txt=txt[:500])
    HISTORICO.insert(0, h)
    try:
        db.inserir_historico(h)
    except Exception as erro:  # noqa: BLE001
        _avisar(f'A alteração foi gravada, mas o histórico não: {db.mensagem_erro(erro)}', 'warning')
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
    return d.strftime('%d/%m/%Y') if d else 'A definir'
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
    return f"{round(sum((v['conclusao'] - v['solicitacao']).days for v in c) / len(c))} dias" if c else '—'
def iniciais(n):
    return ''.join(p[0] for p in n.split()[:2]).upper()
def cor_av(n):
    return CORES_AV[sum(map(ord, n)) % len(CORES_AV)]
# =====================================================================
# Componentes visuais compartilhados
# =====================================================================
def pill(etapa):
    bg, fg = COR_ETAPA[etapa - 1]
    with ui.element('span').classes('pill').style(f'background:{bg};color:{fg}') as p:
        ui.element('span').classes('dot').style(f'background:{fg}')
        ui.label(ETAPAS[etapa - 1])
    return p
def sit_pill(v):
    """Selo de situação (só aparece se a vaga estiver em espera ou cancelada)."""
    if ativa(v) or (concluida(v) and not cancelada(v)):
        return
    bg, fg, ic = COR_SIT[sit(v)]
    with ui.element('span').classes('pill').style(f'background:{bg};color:{fg}') as p:
        ui.icon(ic).classes('text-[14px]')
        ui.label(SITUACOES[sit(v)])
    if v.get('motivo_situacao'):
        p.tooltip(v['motivo_situacao'])
def status_pill_cand(c):
    if cand_ativo(c):
        return
    bg, fg = COR_ST[c['status']]
    p = ui.label(STATUS_CAND[c['status']]).classes('pill').style(f'background:{bg};color:{fg}')
    if c.get('motivo_saida'):
        p.tooltip(c['motivo_saida'])
def avatar(nome):
    return ui.label(iniciais(nome)).classes('av').style(f'background:{cor_av(nome)}')
def layout(ativo, titulo=None):
    """Cabeçalho, menu lateral e rodapé comuns. Retorna um container para diálogos."""
    ui.add_head_html(CSS)
    ui.colors(primary='#4f46e5')
    titulo = titulo or f'Recrutamento & Seleção | {ROTULO[ativo]}'
    script_inatividade()
    badges = {'solicitacoes': sum(v['etapa'] <= E_VALIDACAO and ativa(v) for v in VG()),
              'aprovacoes': sum(v['etapa'] == E_PROPOSTA and ativa(v) and aprov_pendentes(v) > 0 for v in VG()),
              'entrevistas': sum(e['data'] == hoje() for e in ES())}
    drawer = ui.left_drawer(value=True).classes('bg-white border-r border-[#e6e8f0] p-2').props('width=290 behavior=desktop no-swipe-open no-swipe-close')
    with drawer:
        ocultos = {'relatorios': not pode('relatorios'), 'cadastros': not pode('admin.cadastros'),
                   'acessos': not pode('admin.cadastros')}
        for chave, icone, rotulo, destino, secao in MENU:
            if ocultos.get(chave):
                continue
            if secao:
                ui.label(secao).classes('nav-sec')
            on = chave == ativo
            with ui.element('div').classes('nav-item' + (' nav-on' if on else '')).on(
                    'click', lambda d=destino: ui.navigate.to(d)):
                ui.icon(icone).classes('nav-ic')
                ui.label(rotulo).classes('nav-lbl')
                if badges.get(chave):
                    ui.label(str(badges[chave])).classes('nav-badge')
    with ui.header().classes('bg-white text-[#1f1d3a] items-center px-4 py-3 border-b border-[#e6e8f0] gap-3'):
        with ui.element('div').classes('icbox').style('background:linear-gradient(135deg,#6d5dfc,#8b5cf6);width:48px;height:48px'):
            ui.icon('groups', color='white').classes('text-3xl')
        with ui.column().classes('gap-0'):
            ui.label(titulo).classes('text-[21px] font-bold leading-tight')
            ui.label('Central de RH • MCB - HR&GA').classes('muted text-sm')
        ui.space()
        u = sessao()
        if u:
            sino(u)
            with ui.button().props('flat no-caps'):
                with ui.row().classes('items-center gap-2 no-wrap'):
                    avatar(u['nome'])
                    with ui.column().classes('gap-0 items-start max-sm:hidden'):
                        ui.label(u['nome']).classes('text-[13px] font-semibold text-[#1f1d3a]')
                        ui.label(perfil_info(u['perfil'])['nome'] + (f" • {u['departamento']}" if escopo_depto(u) else '')
                                 ).classes('muted text-[11px]')
                with ui.menu():
                    ui.menu_item('Trocar senha', lambda: ui.navigate.to('/trocar-senha'))
                    ui.menu_item('Sair', sair)
    with ui.footer().classes('bg-white text-[#6b6a85] text-xs px-6 py-2 border-t border-[#e6e8f0] items-center gap-3'):
        ui.label('Integrações previstas:')
        for n in ['Teams', 'SharePoint', 'Outlook', 'Approvals', 'Power BI']:
            ui.label(f'• {n}')
        ui.space()
        ui.label('MySQL  •  Protótipo v0.22')
    return ui.element('div')  # container estável para diálogos
def titulo_secao(titulo, sub, botao=None):
    with ui.row().classes('w-full items-end gap-3') as r:
        with ui.column().classes('gap-0'):
            ui.label(titulo).classes('text-[28px] font-bold')
            if sub:
                ui.label(sub).classes('muted')
        ui.space()
        if botao:
            texto, acao_btn = botao
            ui.button(texto, icon='add', on_click=acao_btn).props('no-caps unelevated color=indigo-7')
    return r
def kpi(icone, cor, fundo, rotulo, valor, link, destino, ativo=False):
    """destino: rota (str) ou função chamada no clique."""
    acao_kpi = destino if callable(destino) else (lambda: ui.navigate.to(destino))
    with ui.element('div').classes('card kpi p-4 flex gap-3 w-full' + (' kpi-on' if ativo else '')).style(
            f'background:{fundo}').on('click', acao_kpi):
        with ui.element('div').classes('icbox').style(f'background:{cor}1f'):
            ui.icon(icone).style(f'color:{cor}').classes('text-2xl')
        with ui.column().classes('gap-0 min-w-0'):
            ui.label(rotulo).classes('text-[13px]')
            ui.label(str(valor)).classes('text-[30px] font-bold leading-tight')
            ui.label(f'{link}  →').classes('link mt-2')
def grade(n, minimo=170):
    return ui.element('div').classes('w-full grid gap-3').style(
        f'grid-template-columns:repeat(auto-fit,minmax({minimo}px,1fr))' if n is None else
        f'grid-template-columns:repeat({n},minmax(0,1fr))')
def tabela(colunas, larguras):
    t = ui.element('div').classes('w-full overflow-x-auto')
    with t:
        g = ui.element('div').classes('min-w-[760px]').style(f'display:grid;grid-template-columns:{larguras}')
        with g:
            for h in colunas:
                ui.label(h).classes('th')
    return g
def vazio(texto):
    with ui.column().classes('w-full items-center py-8 gap-2'):
        ui.icon('inbox', color='grey-5').classes('text-4xl')
        ui.label(texto).classes('muted')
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
            ui.button('Cancelar', on_click=d.close).props('flat no-caps')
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
    ops = {None: '— não é usuário do portal —'}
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
    d, card = novo_dialogo(holder, 'Editar solicitação' if v else 'Registrar solicitação aprovada', 560)
    e = v or {}
    area_ini = e.get('area') or (areas[0] if len(areas) == 1 else None)
    with card:
        if not v:
            ui.label('Registre aqui somente requisições já aprovadas no Approvals.').classes('muted text-xs')
        tit = ui.input('Título da vaga *', value=e.get('titulo', '')).classes('w-full').props('outlined maxlength=120')
        with ui.row().classes('w-full no-wrap'):
            area = ui.select(com_atual(areas, e.get('area')), value=area_ini, label='Departamento *').classes('flex-1').props('outlined')
            mot = ui.select(MOTIVOS, value=e.get('motivo', MOTIVOS[0]), label='Motivo').classes('flex-1').props('outlined')
            pos = ui.number('Posições', value=e.get('posicoes', 1), min=1, max=50, format='%d').classes('w-24').props('outlined')
        sol_ini = e.get('solicitante_id') if v else (u['id'] if u and escopo_depto(u) else None)
        with ui.row().classes('w-full no-wrap'):
            sol_u = ui.select(opcoes_solicitante(area_ini, v), value=sol_ini,
                              label='Solicitante (usuário)').classes('flex-1').props('outlined')
            sol = ui.input('Nome do solicitante *', value=e.get('solicitante', '') or (u['nome'] if sol_ini and u else '')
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
                             label='Responsável RH' + (' *' if define_resp else ' (definido pelo RH)')).classes('flex-1').props('outlined')
            if not define_resp:
                resp.props('disable')
            loc = ui.input('Local', value=e.get('local', 'São Paulo - SP')).classes('flex-1').props('outlined')
        with ui.row().classes('w-full no-wrap'):
            contr = ui.select(TIPOS_CONTRATO, value=e.get('tipo_contrato') or 'clt', label='Tipo de contrato').classes('flex-1').props('outlined')
            prio = ui.select(PRIORIDADES, value=e.get('prioridade') or 'normal', label='Prioridade').classes('flex-1').props('outlined')
            prz = ui.input('Prazo desejado', value=e['prazo'].isoformat() if e.get('prazo') else '').classes('flex-1').props('outlined type=date')
        with ui.row().classes('w-full no-wrap'):
            smin = ui.number('Salário mínimo (R$)', value=e.get('salario_min'), min=0, format='%.2f').classes('flex-1').props('outlined')
            smax = ui.number('Salário máximo (R$)', value=e.get('salario_max'), min=0, format='%.2f').classes('flex-1').props('outlined')
        desc = ui.textarea('Descrição / requisitos', value=e.get('descricao', '')).classes('w-full').props('outlined autogrow')
    def salvar():
        t = (tit.value or '').strip()
        nome_sol = (sol.value or '').strip()
        if len(t) < 3 or not area.value or len(nome_sol) < 3 or (define_resp and not resp.value):
            ui.notify('Preencha título (mín. 3 caracteres), departamento, solicitante'
                      + (' e responsável RH.' if define_resp else '.'), type='warning')
            return
        if area.value not in areas and not (v and area.value == v['area']):
            ui.notify('Você só pode registrar vagas do seu departamento.', type='warning')
            return
        sal_min = float(smin.value) if smin.value not in (None, '') else None
        sal_max = float(smax.value) if smax.value not in (None, '') else None
        if sal_min is not None and sal_max is not None and sal_min > sal_max:
            ui.notify('O salário mínimo não pode ser maior que o máximo.', type='warning')
            return
        try:
            prazo = date.fromisoformat(prz.value) if prz.value else None
        except ValueError:
            ui.notify('Informe um prazo válido.', type='warning')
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
        dados = dict(titulo=t, area=area.value, solicitante=nome_sol, solicitante_id=sol_u.value,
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
            log(f'Solicitação editada: {t}', v['id'])
            ui.notify('Solicitação atualizada.', type='positive')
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
            log(f'Solicitação registrada: {t} • {area.value}', nv['id'])
            ui.notify(f'Solicitação {codigo(nv)} registrada.', type='positive')
            alvo = nv['id']
        d.close()
        depois(alvo)
    botoes(d, card, 'Salvar' if v else 'Registrar solicitação', salvar)
    d.open()
def dlg_situacao(holder, v, nova, depois):
    """Colocar em espera, cancelar ou reativar a vaga (com motivo)."""
    if negar('vaga.etapa', v):
        return
    if concluida(v):
        ui.notify('Vaga concluída: a situação não pode ser alterada.', type='warning')
        return
    titulos = {SIT_ESPERA: 'Colocar vaga em espera', SIT_CANCELADA: 'Cancelar vaga', SIT_ATIVA: 'Reativar vaga'}
    sit_ini = sit(v)
    d, card = novo_dialogo(holder, f"{titulos[nova]} — {v['titulo']}", 500)
    with card:
        if nova == SIT_CANCELADA:
            ui.label('A vaga sai do painel de recrutamento e dos indicadores ativos. '
                     'Os candidatos e o histórico são mantidos; você pode reativá-la depois.').classes('text-[13px]')
        elif nova == SIT_ESPERA:
            ui.label('A vaga continua visível, mas não pode avançar de etapa até ser reativada.').classes('text-[13px]')
        else:
            ui.label(f"A vaga volta ao processo na etapa “{ETAPAS[v['etapa'] - 1]}”.").classes('text-[13px]')
        mot = ui.input('Motivo' + (' *' if nova != SIT_ATIVA else ' (opcional)'),
                       placeholder='Ex.: orçamento congelado, posição suspensa pelo gestor...').classes('w-full').props('outlined maxlength=255')
    def salvar():
        m = (mot.value or '').strip()
        if nova != SIT_ATIVA and len(m) < 3:
            ui.notify('Informe o motivo.', type='warning')
            return
        if v not in VAGAS or sit(v) != sit_ini:
            _avisar('A situação desta vaga mudou enquanto o formulário estava aberto. Nada foi alterado.', 'warning')
            d.close()
            depois(v['id'] if v in VAGAS else None)
            return
        r = mudar_situacao(v, nova, m)
        d.close()
        if r:
            ui.notify(f"{v['titulo']}: {SITUACOES[nova]}.", type='positive')
        depois(v['id'] if v in VAGAS else None)
    botoes(d, card, titulos[nova].split(' ')[0], salvar)
    d.open()
def itens_situacao(holder, v, depois):
    """Itens de menu para mudar a situação da vaga (usados em vários menus)."""
    if concluida(v) or not pode('vaga.etapa', v):
        return
    if sit(v) != SIT_ATIVA:
        ui.menu_item('Reativar vaga', lambda v=v: dlg_situacao(holder, v, SIT_ATIVA, depois))
    if sit(v) != SIT_ESPERA:
        ui.menu_item('Colocar em espera', lambda v=v: dlg_situacao(holder, v, SIT_ESPERA, depois))
    if sit(v) != SIT_CANCELADA:
        ui.menu_item('Cancelar vaga', lambda v=v: dlg_situacao(holder, v, SIT_CANCELADA, depois))
def dlg_encerrar_cand(holder, c, status, depois):
    """Reprovar candidato ou registrar desistência."""
    if negar('cand.gerenciar', vaga(c['vaga_id'])):
        return
    futuras = [e for e in ENTREVISTAS if e['cand_id'] == c['id'] and e['data'] >= hoje()]
    d, card = novo_dialogo(holder, f"{'Reprovar' if status == ST_REPROVADO else 'Registrar desistência de'} {c['nome']}", 500)
    with card:
        ui.label('O candidato sai do quadro, mas continua no histórico e na lista de candidatos (filtro “Encerrados”). '
                 'Você pode reativá-lo depois.').classes('text-[13px]')
        mot = ui.input('Motivo *', placeholder='Ex.: perfil técnico, pretensão salarial, aceitou outra proposta...'
                       ).classes('w-full').props('outlined maxlength=255')
        canc = ui.checkbox(f'Cancelar {len(futuras)} entrevista(s) futura(s)', value=True).props('color=indigo-7') if futuras else None
    def salvar():
        m = (mot.value or '').strip()
        if len(m) < 3:
            ui.notify('Informe o motivo.', type='warning')
            return
        if c not in CANDIDATOS or not cand_ativo(c):
            _avisar('Este candidato foi alterado por outra pessoa. Nada foi gravado.', 'warning')
            d.close()
            depois()
            return
        r = encerrar_cand(c, status, m, bool(canc and canc.value))
        d.close()
        if r:
            ui.notify(f"{c['nome']}: {STATUS_CAND[status].lower()}.", type='positive')
        depois()
    botoes(d, card, 'Reprovar' if status == ST_REPROVADO else 'Registrar desistência', salvar)
    d.open()
def reativar_cand_ui(c, depois):
    if negar('cand.gerenciar', vaga(c['vaga_id'])):
        return
    v = vaga(c['vaga_id'])
    if v and not em_andamento(v):
        ui.notify('A vaga deste candidato está concluída ou cancelada. Reative a vaga antes.', type='warning')
        return
    if reativar_cand(c):
        ui.notify(f"{c['nome']} reativado(a) em “{COLUNAS[c['col']][0]}”.", type='positive')
    depois()
def dlg_candidato(holder, depois, vaga_id=None):
    """Cadastra uma pessoa nova (cadastro único) e, se escolhida, já cria a candidatura na vaga."""
    if negar('cand.gerenciar'):
        return
    u = sessao()
    abertas = [v for v in VG() if v['etapa'] in RECRUTAMENTO and ativa(v) and pode('cand.gerenciar', v)]
    sem_vaga_ok = not (u and escopo_depto(u))  # perfis por departamento sempre ligam a pessoa a uma vaga
    if not abertas and not sem_vaga_ok:
        ui.notify('Não há vagas ativas em recrutamento que você possa alterar.', type='warning')
        return
    opcoes = {None: '— só banco de talentos (sem vaga) —'} if sem_vaga_ok else {}
    opcoes.update({v['id']: f"{v['titulo']} • {v['area']}" for v in abertas})
    ids = [v['id'] for v in abertas]
    d, card = novo_dialogo(holder, 'Novo candidato', 560)
    with card:
        ui.label('Cada pessoa tem um cadastro único. Se o e-mail já existir, o cadastro atual é reaproveitado.').classes('muted text-xs')
        nome = ui.input('Nome completo *').classes('w-full').props('outlined maxlength=120')
        with ui.row().classes('w-full no-wrap'):
            email = ui.input('E-mail').classes('flex-1').props('outlined maxlength=160')
            tel = ui.input('Telefone').classes('w-44').props('outlined maxlength=40')
        linkedin = ui.input('LinkedIn (opcional)').classes('w-full').props('outlined maxlength=255')
        tags = ui.input('Competências (separe por vírgula)', placeholder='Ex.: Inglês, Excel').classes('w-full').props('outlined')
        ui.separator().classes('my-1')
        vg = ui.select(opcoes, value=vaga_id if vaga_id in ids else (None if sem_vaga_ok else ids[0]),
                       label='Vaga').classes('w-full').props('outlined')
        col = ui.select({i: c[0] for i, c in enumerate(COLUNAS)}, value=0, label='Etapa da candidatura').classes('w-full').props('outlined')
        ui.label('Use apenas dados fictícios neste protótipo.').classes('muted text-xs')
    def salvar():
        n = (nome.value or '').strip()
        m = (email.value or '').strip().lower()
        if len(n) < 3:
            ui.notify('Informe o nome do candidato.', type='warning')
            return
        if m and not EMAIL_OK.match(m):
            ui.notify('Informe um e-mail válido (ou deixe em branco).', type='warning')
            return
        alvo = vaga(vg.value) if vg.value else None
        if vg.value and (not alvo or alvo['etapa'] not in RECRUTAMENTO or not ativa(alvo)):
            ui.notify('Esta vaga não está mais ativa em recrutamento. Feche e abra o formulário novamente.', type='warning')
            return
        if alvo and negar('cand.gerenciar', alvo):
            return
        existente = pessoa_por_email(m)
        lista_tags = [t.strip() for t in (tags.value or '').split(',') if t.strip()]
        p = existente or dict(id=None, nome=n, email=m, telefone=(tel.value or '').strip(),
                              linkedin=(linkedin.value or '').strip(), tags=lista_tags, resumo='', criado_em=hoje(), versao=1)
        if not alvo:
            if existente:
                ui.notify(f"Já existe um cadastro com este e-mail: {existente['nome']}.", type='warning')
                return
            if _tentar(db.salvar_pessoa, p) is None:
                return
            PESSOAS.append(p)
            PESSOAS.sort(key=lambda x: x['nome'].lower())
            log(f'Candidato cadastrado no banco de talentos: {n}')
            d.close()
            ui.notify(f'{n} cadastrado(a) no banco de talentos.', type='positive')
            depois()
            return
        if existente and any(c['vaga_id'] == alvo['id'] for c in candidaturas_de(existente['id'])):
            ui.notify(f"{existente['nome']} já participa desta vaga.", type='warning')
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
        log(f"Candidato adicionado: {p['nome']} em {alvo['titulo']}" + (' (cadastro existente)' if existente else ''), alvo['id'])
        d.close()
        ui.notify(f"{p['nome']} incluído(a) em {alvo['titulo']}" + (' — cadastro existente reaproveitado' if existente else '') + '.',
                  type='positive')
        depois(alvo['id'])
    botoes(d, card, 'Cadastrar', salvar)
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
        ui.notify('Não há vagas ativas em recrutamento disponíveis para incluir.', type='warning')
        return
    ids = [v['id'] for v in abertas]
    st = dict(vaga=vaga_id if vaga_id in ids else ids[0], busca='', depto='Todos', status='Todos',
              sel={pessoa_id} if pessoa_id else set())
    d, card = novo_dialogo(holder, 'Incluir candidatos do cadastro', 860)
    with card:
        ui.label('Escolha pessoas do cadastro único. Cada uma ganha uma candidatura nova nesta vaga, em “Inscritos”; '
                 'as outras candidaturas dela não mudam.').classes('muted text-xs')
        def trocar_vaga(e):
            st['vaga'] = e.value
            lista.refresh()
        ui.select({v['id']: f"{v['titulo']} • {v['area']} • {codigo(v)}" for v in abertas}, value=st['vaga'],
                  label='Vaga de destino *', on_change=trocar_vaga).classes('w-full').props('outlined')
        with ui.row().classes('w-full no-wrap gap-2 items-center'):
            busca = ui.input(placeholder='Buscar por nome, e-mail ou competência',
                             on_change=lambda e: (st.update(busca=(e.value or '').strip().lower()), lista.refresh())
                             ).props('outlined dense clearable debounce=250').classes('flex-1')
            with busca.add_slot('prepend'):
                ui.icon('search')
            ui.select(['Todos'] + AREAS, value='Todos', label='Depto. da última vaga',
                      on_change=lambda e: (st.update(depto=e.value), lista.refresh())).props('outlined dense').classes('w-44')
            ui.select(['Todos', 'Em processo ativo', 'Sem processo ativo'], value='Todos', label='Situação',
                      on_change=lambda e: (st.update(status=e.value), lista.refresh())).props('outlined dense').classes('w-44')
        with ui.row().classes('w-full items-center'):
            cont = ui.label('').classes('text-[13px] font-semibold')
            ui.space()
            ui.button('Cadastrar pessoa nova', icon='person_add',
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
            t = st['busca']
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
                if t and t not in f"{p['nome']} {p['email']} {' '.join(p['tags'])}".lower():
                    continue
                itens.append((p, ult, vo))
            itens.sort(key=lambda x: x[0]['nome'].lower())
            if not itens:
                vazio('Nenhuma pessoa do cadastro disponível para estes filtros.')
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
                                ui.label(f"Última: {vo['titulo']} • {vo['area']}").classes('text-[12px] text-right')
                                ui.label(f"{COLUNAS[ult['col']][0]} • {fmt(ult['data'])} • {len(candidaturas_de(p['id']))} candidatura(s)").classes('muted text-[11px]')
                            else:
                                ui.label('Banco de talentos — sem candidatura').classes('muted text-[12px]')
                        if ult:
                            status_pill_cand(ult)
            if len(itens) > 300:
                ui.label('Mostrando 300 pessoas. Refine a busca para ver as demais.').classes('muted text-xs')
        lista()
    def salvar():
        alvo = vaga(st['vaga'])
        if not alvo or alvo['etapa'] not in RECRUTAMENTO or not ativa(alvo):
            ui.notify('Esta vaga não está mais ativa em recrutamento. Feche e abra o formulário novamente.', type='warning')
            return
        if negar('cand.gerenciar', alvo):
            return
        if not st['sel']:
            ui.notify('Selecione pelo menos um candidato.', type='warning')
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
            ui.notify(f"{len(feitos)} candidato(s) incluído(s) em {alvo['titulo']}.", type='positive')
        if falhas:
            ui.notify(f'{falhas} candidato(s) não foram gravados. Tente novamente.', type='warning')
        depois(alvo['id'])
    botoes(d, card, 'Incluir na vaga', salvar)
    d.open()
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
        ui.notify('Nenhuma entrevista para exportar.', type='warning')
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
        _avisar(f'A entrevista foi salva, mas o pedido ao {prov.title()} não: {db.mensagem_erro(erro)}', 'warning')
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
    d, card = novo_dialogo(holder, 'Integração com Teams e Bookings', 620)
    try:
        fila = db.resumo_integracao()
    except Exception:  # noqa: BLE001 — migração 0011 ainda não aplicada
        fila = {}
    with card:
        ui.label('No modo manual nada é enviado à Microsoft: o RH usa o atalho “Criar reunião no Teams”, cola o link '
                 'e pode baixar o convite (.ics). Os modos automáticos exigem um aplicativo registrado no Entra ID '
                 'pelo administrador do tenant.').classes('muted text-xs')
        modo = ui.select(MODOS_AGENDA, value=PARAM.get('agenda_modo') or 'manual', label='Modo').classes('w-full').props('outlined')
        org = ui.input('Organizador das reuniões (e-mail da caixa do RH)', value=PARAM.get('agenda_organizador') or '').classes('w-full').props('outlined')
        with ui.row().classes('w-full no-wrap'):
            ten = ui.input('Tenant ID', value=PARAM.get('graph_tenant_id') or '').classes('flex-1').props('outlined')
            cli = ui.input('Client ID do aplicativo', value=PARAM.get('graph_client_id') or '').classes('flex-1').props('outlined')
        with ui.row().classes('w-full no-wrap'):
            biz = ui.input('Bookings: ID do negócio (e-mail da página)', value=PARAM.get('bookings_business_id') or '').classes('flex-1').props('outlined')
            srv = ui.input('Bookings: ID do serviço', value=PARAM.get('bookings_service_id') or '').classes('flex-1').props('outlined')
        pag = ui.input('Página pública do Bookings (opcional, para enviar ao candidato)', value=PARAM.get('bookings_pagina') or '').classes('w-full').props('outlined')
        conv = ui.switch('Convidar o candidato automaticamente (e-mail do cadastro)',
                         value=PARAM.get('agenda_convidar_candidato') == '1').props('color=indigo-7')
        tem_segredo = bool(os.environ.get('GRAPH_CLIENT_SECRET'))
        ui.label(('✔ GRAPH_CLIENT_SECRET definido no servidor.' if tem_segredo else
                  '✖ GRAPH_CLIENT_SECRET não definido: os modos automáticos ficam parados.')).classes('text-[13px]').style(
            'color:#1f9d55' if tem_segredo else 'color:#b42318')
        ui.label('Fila: ' + (', '.join(f'{k}: {n}' for k, n in fila.items()) or 'vazia')).classes('muted text-xs')
        async def agora():
            if not integracao_ativa():
                ui.notify('Integração inativa (modo manual ou segredo ausente).', type='warning')
                return
            try:
                n = await processar_fila_async()
                ui.notify(f'{n} entrevista(s) sincronizada(s).', type='positive')
            except Exception as erro:  # noqa: BLE001
                ui.notify(f'Falha na sincronização: {erro}', type='negative', multi_line=True)
        ui.button('Processar fila agora', icon='sync', on_click=agora).props('flat no-caps color=indigo-7')
    def salvar():
        url = (pag.value or '').strip()
        if url and not url.startswith('https://'):
            ui.notify('A página do Bookings deve começar com https://', type='warning')
            return
        valores = dict(agenda_modo=modo.value, agenda_organizador=(org.value or '').strip().lower(),
                       graph_tenant_id=(ten.value or '').strip(), graph_client_id=(cli.value or '').strip(),
                       bookings_business_id=(biz.value or '').strip(), bookings_service_id=(srv.value or '').strip(),
                       bookings_pagina=url, agenda_convidar_candidato='1' if conv.value else '0')
        if modo.value == 'teams' and not valores['agenda_organizador']:
            ui.notify('Informe o e-mail do organizador para o modo Teams.', type='warning')
            return
        if modo.value == 'bookings' and not valores['bookings_business_id']:
            ui.notify('Informe o ID do negócio do Bookings.', type='warning')
            return
        if _tentar(db.salvar_parametros, valores) is None:
            return
        PARAM.update(valores)
        log(f"Integração de agenda configurada: {MODOS_AGENDA[modo.value]}")
        d.close()
        ui.notify('Configuração salva.', type='positive')
        depois()
    botoes(d, card, 'Salvar', salvar)
    d.open()
# ---- parecer pós-entrevista
def dlg_parecer(holder, e, depois):
    if not pode_parecer(e):
        ui.notify('O parecer fica disponível depois do início da entrevista, para entrevistadores e RH.', type='warning')
        return
    u = sessao()
    c = cand(e['cand_id'])
    v = vaga(c['vaga_id'])
    atual = next((p for p in PARECERES if p['entrevista_id'] == e['id'] and p['usuario_id'] == u['id']), {})
    d, card = novo_dialogo(holder, f"Parecer — {c['nome']}", 580)
    with card:
        ui.label(f"{e['tipo']} • {fmt(e['data'])} {hhmm(e['inicio'])} • {v['titulo']}").classes('muted text-[13px]')
        ui.label('Nota geral (1 a 5)').classes('text-[13px] font-semibold mt-2')
        nota = ui.toggle(NOTAS, value=atual.get('nota') or 3).props('unelevated toggle-color=indigo-7')
        ui.label('Recomendação').classes('text-[13px] font-semibold mt-2')
        rec = ui.toggle(RECOMENDACOES, value=atual.get('rec') or 'talvez').props('no-caps unelevated toggle-color=indigo-7')
        fortes = ui.textarea('Pontos fortes', value=atual.get('fortes', '')).classes('w-full').props('outlined autogrow maxlength=2000')
        atencao = ui.textarea('Pontos de atenção', value=atual.get('atencao', '')).classes('w-full').props('outlined autogrow maxlength=2000')
        ui.label('Cada entrevistador registra o próprio parecer. Salvar de novo substitui o seu parecer anterior.').classes('muted text-xs')
    def salvar():
        if e not in ENTREVISTAS:
            _avisar('Esta entrevista foi cancelada por outra pessoa. Nada foi gravado.', 'warning')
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
        ui.notify('Parecer salvo.', type='positive')
        depois()
    botoes(d, card, 'Salvar parecer', salvar)
    d.open()
def resumo_pareceres(e):
    for p in pareceres_de(e):
        bg, fg = COR_REC.get(p['rec'], ('#eef0f7', '#45435e'))
        with ui.row().classes('items-center gap-2 mt-1 no-wrap'):
            ui.label('★' * p['nota'] + '☆' * (5 - p['nota'])).classes('text-[13px]').style('color:#c26c00')
            ui.label(RECOMENDACOES.get(p['rec'], p['rec'])).classes('pill').style(f'background:{bg};color:{fg}')
            ui.label(p['autor']).classes('muted text-[11px]')
        if p['fortes']:
            ui.label(f"Pontos fortes: {p['fortes']}").classes('text-[12px] whitespace-pre-line')
        if p['atencao']:
            ui.label(f"Atenção: {p['atencao']}").classes('text-[12px] whitespace-pre-line')
def dlg_pareceres_cand(holder, c, depois):
    ents = sorted((e for e in ENTREVISTAS if e['cand_id'] == c['id']), key=lambda e: (e['data'], hhmm(e['inicio'])), reverse=True)
    d, card = novo_dialogo(holder, f"Entrevistas e pareceres — {c['nome']}", 640)
    with card:
        if not ents:
            vazio('Nenhuma entrevista registrada para esta candidatura.')
        with ui.column().classes('w-full gap-2 max-h-[60vh] overflow-y-auto'):
            for e in ents:
                with ui.column().classes('w-full gap-0 p-3 rounded').style('background:#f7f7fb'):
                    with ui.row().classes('w-full items-center no-wrap'):
                        with ui.column().classes('gap-0 flex-1 min-w-0'):
                            ui.label(f"{e['tipo']} • {fmt(e['data'])} {hhmm(e['inicio'])}–{hhmm(e['fim'])}").classes('font-semibold text-[13px]')
                            ui.label('Entrevistadores: ' + (', '.join(nomes_entrevistadores(e)) or 'a definir')).classes('muted text-[11px]')
                        if pode_parecer(e):
                            ui.button('Registrar parecer', icon='rate_review',
                                      on_click=lambda e=e: (d.close(), dlg_parecer(holder, e, depois))).props('no-caps outline dense color=indigo-7')
                    if not pareceres_de(e):
                        ui.label('Sem parecer.' if ja_ocorreu(e) else 'Entrevista ainda não aconteceu.').classes('muted text-[12px] mt-1')
                    resumo_pareceres(e)
        with ui.row().classes('w-full justify-end'):
            ui.button('Fechar', on_click=d.close).props('flat no-caps')
    d.open()
# ---- formulário de agendamento
def dlg_entrevista(holder, depois, c=None, ent=None):
    if negar('entrevista.gerenciar'):
        return
    lista = [c] if c else [k for k in CS_ativos() if k['col'] < COL_CONTRATADO]
    if ent:
        lista = [cand(ent['cand_id'])]
    lista = [k for k in lista if k and cand_ativo(k) and pode('entrevista.gerenciar', vaga(k['vaga_id']))]
    if not lista:
        ui.notify('Nenhum candidato ativo disponível para o seu perfil.', type='warning')
        return
    e = ent or {}
    versao_ini = ent.get('versao') if ent else None
    u = sessao()
    ent_ini = list(e.get('entrevistadores') or ([u['id']] if u and u['perfil'] != 'DEV' else []))
    d, card = novo_dialogo(holder, 'Reagendar entrevista' if ent else 'Agendar entrevista', 600)
    with card:
        ck = ui.select({k['id']: f"{k['nome']} — {vaga(k['vaga_id'])['titulo']}" for k in lista},
                       value=lista[0]['id'], label='Candidato').classes('w-full').props('outlined')
        with ui.row().classes('w-full no-wrap'):
            dt = ui.input('Data', value=(e.get('data') or hoje() + timedelta(days=1)).isoformat()).classes('flex-1').props(
                f'outlined type=date min={hoje().isoformat()}')
            tp = ui.select(TIPOS_ENT, value=e.get('tipo', TIPOS_ENT[0]), label='Tipo').classes('flex-1').props('outlined')
        with ui.row().classes('w-full no-wrap'):
            ini = ui.input('Início', value=hhmm(e.get('inicio', '10:00'))).classes('flex-1').props('outlined type=time')
            fim = ui.input('Fim', value=hhmm(e.get('fim', '10:30'))).classes('flex-1').props('outlined type=time')
        quem = ui.select(opcoes_entrevistadores(ent_ini), value=ent_ini, multiple=True, label='Entrevistadores').classes('w-full').props(
            'outlined use-chips')
        with ui.row().classes('w-full no-wrap items-center'):
            mod = ui.select(MODALIDADES, value=e.get('modalidade') or 'teams', label='Modalidade').classes('w-48').props('outlined')
            local = ui.input('Local (sala / endereço)', value=e.get('local', '')).classes('flex-1').props('outlined maxlength=160')
        link = ui.input('Link do Teams', value=e.get('teams', ''),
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
                ui.notify('Informe a data antes.', type='warning')
                return
            emails = emails_convite(k, quem.value)
            v = vaga(k['vaga_id']) if k else None
            ui.navigate.to(link_nova_reuniao(assunto_ent(k, v, tp.value), data, ini.value, fim.value, emails,
                                             f"Entrevista de {k['nome'] if k else ''}"), new_tab=True)
            ui.notify('Crie a reunião no Teams e cole o link aqui.', type='info')
        def abrir_presencial():
            k = cand(ck.value)
            try:
                data = date.fromisoformat(dt.value)
            except (TypeError, ValueError):
                ui.notify('Informe a data antes.', type='warning')
                return
            endereco = (local.value or '').strip()
            if len(endereco) < 2:
                ui.notify('Informe o endereço / sala antes de abrir o convite.', type='warning')
                return
            v = vaga(k['vaga_id']) if k else None
            ui.navigate.to(link_convite_presencial(assunto_ent(k, v, tp.value), data, ini.value, fim.value,
                                                   emails_convite(k, quem.value), endereco,
                                                   f"Entrevista presencial de {k['nome'] if k else ''}\nLocal: {endereco}"), new_tab=True)
            ui.notify('Confira o convite no Outlook e clique em Enviar.', type='info')
        with ui.row().classes('w-full items-center gap-2') as atalho:
            bt_teams = ui.button('Criar reunião no Teams', icon='video_call', on_click=abrir_teams).props('outline no-caps dense color=indigo-7')
            bt_pres = ui.button('Criar convite presencial', icon='place', on_click=abrir_presencial).props('outline no-caps dense color=indigo-7')
            dica = ui.label('').classes('muted text-xs')
        mod.on_value_change(lambda _: mostrar_campos())
        mostrar_campos()
        aviso = ui.label('').classes('text-[13px]').style('color:#c26c00;white-space:pre-line')
    def validar():
        try:
            data = date.fromisoformat(dt.value)
        except (TypeError, ValueError):
            ui.notify('Informe uma data válida.', type='warning')
            return None
        hi, hf = hhmm(ini.value), hhmm(fim.value)
        if len(hi) != 5 or len(hf) != 5 or hf <= hi:
            ui.notify('O horário de fim deve ser depois do início.', type='warning')
            return None
        mudou = not ent or (data, hi) != (ent['data'], hhmm(ent['inicio']))
        if mudou and datetime.combine(data, datetime.strptime(hi, '%H:%M').time()) <= datetime.now():
            ui.notify('Não é possível agendar entrevista em data ou horário que já passou.', type='warning')
            return None
        lk = (link.value or '').strip() if mod.value == 'teams' else (e.get('teams') or '')
        if mod.value == 'teams' and lk and not lk.startswith('https://teams.microsoft.com/') and not lk.startswith('https://teams.live.com/'):
            ui.notify('O link deve começar com https://teams.microsoft.com/', type='warning')
            return None
        if mod.value == 'presencial' and len((local.value or '').strip()) < 2:
            ui.notify('Informe o local da entrevista presencial.', type='warning')
            return None
        k = cand(ck.value)
        if not k or not cand_ativo(k):
            ui.notify('Este candidato foi removido ou encerrado por outra pessoa. Feche o formulário.', type='warning')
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
        ui.notify('Entrevista salva.', type='positive')
        depois()
    def salvar():
        r = validar()
        if not r:
            return
        dados, k = r
        avisos = conflitos_ent(dados['cand_id'], dados['data'], dados['inicio'], dados['fim'], dados['entrevistadores'], ent)
        if avisos:
            aviso.set_text('⚠ ' + '\n⚠ '.join(avisos))
            dlg_confirmar(holder, 'Conflito de horário', '\n'.join(avisos) + '\n\nSalvar mesmo assim?', 'Salvar mesmo assim',
                          lambda: gravar_ent(dados, k))
            return
        gravar_ent(dados, k)
    botoes(d, card, 'Salvar', salvar)
    d.open()
# ---------------------------------------------------------------------
# v0.19 — convites, proposta, posições e observações da vaga
# ---------------------------------------------------------------------
def emails_convite(c, entrevistadores):
    """E-mails dos entrevistadores + do candidato (sem repetir)."""
    emails = [usuario(uid)['email'] for uid in (entrevistadores or []) if usuario(uid) and usuario(uid).get('email')]
    if c and c.get('email'):
        emails.append(c['email'])
    vistos = set()
    return [x for x in emails if not (x.lower() in vistos or vistos.add(x.lower()))]
def link_convite_presencial(assunto, data, ini, fim, emails, endereco, texto=''):
    """Abre 'Novo evento' no Outlook na Web com local físico (sem sala online)."""
    from urllib.parse import quote, urlencode
    q = {'subject': assunto, 'startdt': f'{data.isoformat()}T{hhmm(ini)}:00-03:00',
         'enddt': f'{data.isoformat()}T{hhmm(fim)}:00-03:00', 'location': endereco, 'path': '/calendar/action/compose'}
    if emails:
        q['to'] = ','.join(emails)
    if texto:
        q['body'] = texto
    return 'https://outlook.office.com/calendar/deeplink/compose?' + urlencode(q, quote_via=quote)
def proposta(c):
    return PROPOSTAS.get(c['id']) if c and c.get('id') else None
def proposta_aceita(c):
    p = proposta(c)
    return bool(p and p['status'] == 'aceita')
def preenchidas(v):
    return sum(1 for c in ativos_da_vaga(v['id']) if c['col'] == COL_CONTRATADO) if v else 0
def moeda(x):
    return ('R$ ' + f'{x:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')) if x is not None else ''
def faixa(v):
    a, b = v.get('salario_min'), v.get('salario_max')
    if a is None and b is None:
        return 'A definir'
    if a is not None and b is not None:
        return f'{moeda(a)} a {moeda(b)}'
    return ('a partir de ' + moeda(a)) if a is not None else ('até ' + moeda(b))
def fechar_se_completa(v):
    """2.8: conclui a vaga quando todas as posições foram preenchidas e o controle de aprovações está completo."""
    if not v or v['etapa'] != E_PROPOSTA or preenchidas(v) < int(v['posicoes'] or 1):
        return
    ok, motivo, _ = pode_avancar(v)
    if not ok:
        _avisar(f"Todas as posições preenchidas, mas a vaga ainda não pode ser concluída: {motivo}", 'warning')
        return
    if mudar_etapa(v, E_CONCLUIDA, 'todas as posições preenchidas'):
        _avisar(f"{v['titulo']}: todas as posições preenchidas — vaga concluída.", 'positive')
def dlg_proposta(holder, c, depois):
    """2.7: salário, início e situação da proposta. Só com proposta aceita o candidato vai para Contratado."""
    v = vaga(c['vaga_id'])
    if negar('cand.gerenciar', v):
        return
    p = dict(proposta(c) or {})
    d, card = novo_dialogo(holder, f"Proposta — {c['nome']}", 520)
    with card:
        if v:
            ui.label(f"{v['titulo']} • faixa da vaga: {faixa(v)}").classes('muted text-xs')
        with ui.row().classes('w-full no-wrap'):
            sal = ui.number('Salário proposto (R$)', value=p.get('salario'), min=0, format='%.2f').classes('flex-1').props('outlined')
            ini = ui.input('Data de início', value=p['inicio'].isoformat() if p.get('inicio') else '').classes('flex-1').props(
                'outlined type=date')
        stt = ui.select(STATUS_PROP, value=p.get('status') or 'enviada', label='Situação').classes('w-full').props('outlined')
        obs = ui.textarea('Observação', value=p.get('obs', '')).classes('w-full').props('outlined autogrow maxlength=500')
        if p.get('quando'):
            ui.label(f"Última atualização: {p['quando'].strftime('%d/%m/%Y %H:%M')}" + (f" por {p['autor']}" if p.get('autor') else '')
                     ).classes('muted text-xs')
    def salvar():
        try:
            inicio = date.fromisoformat(ini.value) if ini.value else None
        except ValueError:
            ui.notify('Informe uma data de início válida.', type='warning')
            return
        if stt.value == 'aceita' and (sal.value in (None, '') or not inicio):
            ui.notify('Para proposta aceita, informe salário e data de início.', type='warning')
            return
        if stt.value != 'aceita' and c['col'] == COL_CONTRATADO:
            ui.notify('O candidato já está em Contratado. Volte-o para Proposta antes de mudar a situação.', type='warning')
            return
        u = sessao()
        novo = dict(cand_id=c['id'], salario=float(sal.value) if sal.value not in (None, '') else None, inicio=inicio,
                    status=stt.value, obs=(obs.value or '').strip(), autor=u['nome'] if u else '',
                    quando=datetime.now().replace(microsecond=0))
        try:
            db.salvar_proposta(novo)
        except Exception as erro:  # noqa: BLE001
            _avisar(f'Erro ao salvar no MySQL — a proposta NÃO foi gravada: {db.mensagem_erro(erro)}')
            return
        ant = (p.get('status') if p else None)
        PROPOSTAS[c['id']] = novo
        log(f"{c['nome']}: proposta {STATUS_PROP[novo['status']].lower()}"
            + (f" ({moeda(novo['salario'])}, início {fmt(inicio)})" if novo['salario'] is not None else '')
            + (' — atualizada' if ant else ''), c['vaga_id'])
        d.close()
        ui.notify('Proposta salva.', type='positive')
        depois()
    botoes(d, card, 'Salvar', salvar)
    d.open()
def obs_da_vaga(v):
    return [o for o in OBS_VAGA if v and o['vaga_id'] == v['id']]
def dlg_obs_vaga(holder, v, depois):
    """2.13: observações da equipe na vaga."""
    d, card = novo_dialogo(holder, f"Observações — {v['titulo']}", 560)
    u = sessao()
    with card:
        lista = ui.column().classes('w-full gap-2').style('max-height:340px;overflow-y:auto')
        def desenhar():
            lista.clear()
            with lista:
                obs = obs_da_vaga(v)
                if not obs:
                    ui.label('Nenhuma observação registrada.').classes('muted text-sm')
                for o in obs:
                    with ui.column().classes('w-full gap-0 p-2 rounded').style('background:#f4f6fb'):
                        with ui.row().classes('w-full items-center no-wrap'):
                            ui.label(f"{o['autor'] or '—'} • {o['quando'].strftime('%d/%m/%Y %H:%M')}").classes('muted text-xs')
                            ui.space()
                            if u and (o['autor'] == u['nome'] or pode('admin.cadastros')):
                                ui.button(icon='delete', on_click=lambda o=o: excluir(o)).props('flat dense round size=sm color=grey-7')
                        ui.label(o['texto']).classes('text-[13px]').style('white-space:pre-line')
        txt = ui.textarea('Nova observação').classes('w-full').props('outlined autogrow maxlength=2000')
        def excluir(o):
            try:
                db.excluir_obs_vaga(o['id'])
            except Exception as erro:  # noqa: BLE001
                _avisar(f'Erro ao excluir no MySQL: {db.mensagem_erro(erro)}')
                return
            OBS_VAGA.remove(o)
            desenhar()
        def adicionar():
            t = (txt.value or '').strip()
            if len(t) < 2:
                ui.notify('Escreva a observação.', type='warning')
                return
            o = dict(id=None, vaga_id=v['id'], autor=u['nome'] if u else '', texto=t,
                     quando=datetime.now().replace(microsecond=0))
            try:
                db.inserir_obs_vaga(o)
            except Exception as erro:  # noqa: BLE001
                _avisar(f'Erro ao salvar no MySQL — a observação NÃO foi gravada: {db.mensagem_erro(erro)}')
                return
            OBS_VAGA.insert(0, o)
            txt.set_value('')
            desenhar()
        desenhar()
        with ui.row().classes('w-full justify-end gap-2'):
            ui.button('Adicionar', icon='add', on_click=adicionar).props('unelevated no-caps color=indigo-9')
            ui.button('Fechar', on_click=lambda: (d.close(), depois(v['id']))).props('flat no-caps')
    d.open()
# ---------------------------------------------------------------------
# v0.20 — prazos, alertas, avisos e Minha área
# ---------------------------------------------------------------------
def limite(chave, padrao):
    try:
        return max(1, int(PARAM.get(chave) or padrao))
    except (TypeError, ValueError):
        return padrao
def dias_na_etapa(v):
    base = v.get('data_etapa') or v.get('inicio') or v.get('solicitacao')
    return (hoje() - base).days if base else 0
def dias_cand(c):
    return (hoje() - c['data']).days if c.get('data') else 0
def vaga_parada(v):
    return ativa(v) and em_andamento(v) and dias_na_etapa(v) > limite('alerta_dias_vaga', 10)
def cand_parado(c):
    v = vaga(c['vaga_id'])
    return bool(v and ativa(v) and em_andamento(v) and cand_ativo(c) and c['col'] < COL_CONTRATADO
                and dias_cand(c) > limite('alerta_dias_cand', 7))
def proposta_parada(c):
    p = proposta(c)
    return bool(p and p['status'] == 'enviada' and cand_ativo(c) and p.get('quando')
                and (datetime.now() - p['quando']).days > limite('alerta_dias_proposta', 5))
def minha_vaga(v, u):
    """Vagas que dizem respeito ao usuário: conduz, solicitou ou (perfil de departamento) são do seu departamento."""
    if not u or not v:
        return False
    if u['perfil'] == 'DEV':
        return True
    return (e_responsavel(v, u) or v.get('solicitante_id') == u['id']
            or (escopo_depto(u) and v['area'] == u['departamento']))
def minhas_entrevistas(u, futuras=True):
    base = entrevistas_futuras() if futuras else ES()
    return [e for e in base if u and u['id'] in (e.get('entrevistadores') or [])]
def meus_pareceres_pendentes(u):
    return sorted((e for e in ES() if u and u['id'] in (e.get('entrevistadores') or []) and ja_ocorreu(e)
                   and not any(p['usuario_id'] == u['id'] for p in pareceres_de(e))
                   and cand(e['cand_id']) and cand_ativo(cand(e['cand_id']))), key=lambda e: (e['data'], e['inicio']))
def alertas_usuario(u):
    """Pendências calculadas (não ficam gravadas): o que depende do usuário agora."""
    if not u:
        return []
    al = []
    conduz = [v for v in VG() if em_andamento(v) and (e_responsavel(v, u) or u['perfil'] == 'DEV')]
    minhas = [v for v in VG() if em_andamento(v) and minha_vaga(v, u)]
    for v in minhas:
        if vaga_parada(v):
            al.append(dict(icone='hourglass_bottom', cor='#b42318', rota=f"/?vaga_sel={v['id']}",
                           txt=f"{v['titulo']}: {dias_na_etapa(v)} dias em “{ETAPAS[v['etapa'] - 1]}”"))
    if pode('vaga.responsavel'):
        for v in VG():
            if em_andamento(v) and ativa(v) and not v['responsavel']:
                al.append(dict(icone='person_add', cor='#c26c00', rota=f"/?vaga_sel={v['id']}",
                               txt=f"{v['titulo']}: solicitação sem Responsável RH"))
    for v in conduz:
        if v['etapa'] == E_PROPOSTA and ativa(v) and aprov_pendentes(v):
            al.append(dict(icone='fact_check', cor='#c26c00', rota='/aprovacoes',
                           txt=f"{v['titulo']}: {aprov_pendentes(v)} aprovação(ões) a registrar"))
        for c in ativos_da_vaga(v['id']):
            if cand_parado(c):
                al.append(dict(icone='person_off', cor='#c26c00', rota=f"/ats?vaga_id={v['id']}",
                               txt=f"{c['nome']}: {dias_cand(c)} dias em “{COLUNAS[c['col']][0]}” ({v['titulo']})"))
            if proposta_parada(c):
                al.append(dict(icone='mark_email_unread', cor='#c26c00', rota=f"/ats?vaga_id={v['id']}",
                               txt=f"{c['nome']}: proposta enviada há {(datetime.now() - proposta(c)['quando']).days} dias sem resposta"))
    for e in minhas_entrevistas(u):
        if e['data'] == hoje():
            c = cand(e['cand_id'])
            al.append(dict(icone='event', cor='#2f6fde', rota='/entrevistas?filtro=minhas',
                           txt=f"Hoje {hhmm(e['inicio'])}: entrevista com {c['nome'] if c else 'candidato'}"))
    for e in meus_pareceres_pendentes(u):
        c = cand(e['cand_id'])
        al.append(dict(icone='rate_review', cor='#2f6fde', rota='/entrevistas?filtro=parecer',
                       txt=f"Parecer pendente: {c['nome'] if c else 'candidato'} ({fmt(e['data'])})"))
    return al
def novidades_usuario(u, limite_itens=15):
    """O que mudou nas vagas do usuário desde a última vez que ele abriu o sino (feito por outras pessoas)."""
    if not u:
        return []
    try:
        visto = datetime.fromisoformat(app.storage.user.get('avisos_visto') or '2000-01-01T00:00:00')
    except (TypeError, ValueError):
        visto = datetime(2000, 1, 1)
    ids = {v['id'] for v in VG() if minha_vaga(v, u)}
    meu = f" — por {u['nome']}"
    return [h for h in HISTORICO if h['quando'] > visto and h.get('vaga_id') in ids and not h['txt'].endswith(meu)][:limite_itens]
def sino(u):
    al, nov = alertas_usuario(u), novidades_usuario(u)
    total = len(al) + len(nov)
    def marcar_lidas():
        app.storage.user['avisos_visto'] = datetime.now().replace(microsecond=0).isoformat()
        ui.notify('Novidades marcadas como lidas.', type='info')
    with ui.button(icon='notifications').props('flat round color=grey-8'):
        if total:
            ui.badge(str(total if total < 100 else '99+'), color='red').props('floating')
        with ui.menu().classes('p-0').style('width:380px;max-width:95vw'):
            with ui.column().classes('w-full gap-0'):
                ui.label('Pendências').classes('font-bold text-sm px-3 pt-3 pb-1')
                if not al:
                    ui.label('Nada pendente para você.').classes('muted text-xs px-3 pb-2')
                for a in al[:20]:
                    with ui.row().classes('w-full items-center no-wrap gap-2 px-3 py-1 cursor-pointer hover:bg-[#f4f6fb]').on(
                            'click', lambda r=a['rota']: ui.navigate.to(r)):
                        ui.icon(a['icone']).style(f"color:{a['cor']}").classes('text-lg')
                        ui.label(a['txt']).classes('text-[12px]')
                if len(al) > 20:
                    ui.link(f'Ver todas ({len(al)})', '/inicio').classes('text-xs px-3')
                ui.separator().classes('my-1')
                with ui.row().classes('w-full items-center px-3'):
                    ui.label('Novidades nas suas vagas').classes('font-bold text-sm')
                    ui.space()
                    if nov:
                        ui.button('Marcar como lidas', on_click=marcar_lidas).props('flat dense no-caps size=sm color=indigo-7')
                if not nov:
                    ui.label('Nenhuma novidade desde a última leitura.').classes('muted text-xs px-3 pb-3')
                for h in nov:
                    with ui.row().classes('w-full items-start no-wrap gap-2 px-3 py-1 cursor-pointer hover:bg-[#f4f6fb]').on(
                            'click', lambda h=h: ui.navigate.to(f"/?vaga_sel={h['vaga_id']}")):
                        ui.label(h['quando'].strftime('%d/%m %H:%M')).classes('muted text-[11px] w-16 shrink-0')
                        ui.label(h['txt']).classes('text-[12px]')
                ui.element('div').classes('pb-2')
def dlg_prazos(holder, depois):
    if negar('admin.cadastros'):
        return
    d, card = novo_dialogo(holder, 'Prazos dos alertas', 460)
    with card:
        ui.label('Um alerta aparece quando o item passa do número de dias abaixo.').classes('muted text-xs')
        nv = ui.number('Vaga parada na mesma etapa (dias)', value=limite('alerta_dias_vaga', 10), min=1, max=365, format='%d').classes('w-full').props('outlined')
        nc = ui.number('Candidato parado na mesma coluna (dias)', value=limite('alerta_dias_cand', 7), min=1, max=365, format='%d').classes('w-full').props('outlined')
        np_ = ui.number('Proposta enviada sem resposta (dias)', value=limite('alerta_dias_proposta', 5), min=1, max=365, format='%d').classes('w-full').props('outlined')
    def salvar():
        valores = {'alerta_dias_vaga': str(int(nv.value or 10)), 'alerta_dias_cand': str(int(nc.value or 7)),
                   'alerta_dias_proposta': str(int(np_.value or 5))}
        try:
            db.salvar_parametros(valores)
        except Exception as erro:  # noqa: BLE001
            _avisar(f'Erro ao salvar no MySQL: {db.mensagem_erro(erro)}')
            return
        PARAM.update(valores)
        log('Prazos dos alertas alterados: ' + ', '.join(f'{k.split("_")[-1]} {v} dias' for k, v in valores.items()))
        d.close()
        ui.notify('Prazos atualizados.', type='positive')
        depois()
    botoes(d, card, 'Salvar', salvar)
    d.open()
@ui.page('/inicio')
def pg_inicio():
    """2.11: tela inicial por perfil — mostra só as seções que fazem sentido para quem está logado."""
    if (r := guarda(None)) is not None:
        return r
    holder = layout('inicio', f"Recrutamento & Seleção | Minha área")
    u = sessao()
    def atualizar(_=None):
        corpo.refresh()
    def linha(icone, cor, txt, sub, rota):
        with ui.row().classes('w-full items-center no-wrap gap-3 py-2 px-2 rounded cursor-pointer hover:bg-[#f4f6fb]').on(
                'click', lambda r=rota: ui.navigate.to(r)):
            ui.icon(icone).style(f'color:{cor}').classes('text-xl')
            with ui.column().classes('gap-0 min-w-0'):
                ui.label(txt).classes('text-[13px] font-semibold')
                if sub:
                    ui.label(sub).classes('muted text-[12px]')
    def secao(titulo, itens, vazio_txt, render, mais=None):
        with ui.element('div').classes('card p-4 w-full'):
            with ui.row().classes('w-full items-center'):
                ui.label(f'{titulo} ({len(itens)})').classes('font-bold')
                ui.space()
                if mais:
                    ui.link('Ver tudo →', mais).classes('link text-xs')
            if not itens:
                ui.label(vazio_txt).classes('muted text-sm mt-1')
            for x in itens[:8]:
                render(x)
    @ui.refreshable
    def corpo():
        conduz = [v for v in VG() if em_andamento(v) and e_responsavel(v, u)]
        solic = [v for v in VG() if em_andamento(v) and (v.get('solicitante_id') == u['id']
                                                         or (escopo_depto(u) and v['area'] == u['departamento']))]
        ents = minhas_entrevistas(u)
        pend_par = meus_pareceres_pendentes(u)
        aprov = [v for v in VG() if v['etapa'] == E_PROPOSTA and ativa(v) and aprov_pendentes(v) and minha_vaga(v, u)]
        al = alertas_usuario(u)
        botao = ('Prazos dos alertas', lambda: dlg_prazos(holder, atualizar)) if pode('admin.cadastros') else None
        with titulo_secao(f"Olá, {u['nome'].split()[0]}", 'O que depende de você e o andamento das suas vagas.'):
            if botao:
                ui.button(botao[0], icon='tune', on_click=botao[1]).props('outline no-caps color=indigo-7')
        with grade(None, 190).classes('mt-2'):
            kpi('notifications_active', '#b42318', '#fff', 'Pendências', len(al), 'Ver abaixo', lambda: None)
            if conduz or pode('vaga.responsavel'):
                kpi('work_outline', COR_RECR, '#fff', 'Vagas que conduzo', len(conduz), 'Vagas em andamento', '/ats')
            if solic:
                kpi('assignment', COR_SOLIC, '#fff', 'Minhas solicitações' if not escopo_depto(u) else 'Vagas do departamento',
                    len(solic), 'Ver solicitações', '/solicitacoes')
            kpi('event', COR_RECR, '#fff', 'Minhas próximas entrevistas', len(ents), 'Ver entrevistas', '/entrevistas?filtro=minhas')
            if aprov:
                kpi('fact_check', COR_APROV, '#fff', 'Aprovações em acompanhamento', len(aprov), 'Ver aprovações', '/aprovacoes')
        with ui.element('div').classes('w-full grid gap-3 mt-3').style('grid-template-columns:repeat(auto-fit,minmax(420px,1fr))'):
            secao('Pendências', al, 'Nada pendente para você. 🎉',
                  lambda a: linha(a['icone'], a['cor'], a['txt'], '', a['rota']))
            if conduz or pode('vaga.responsavel'):
                secao('Vagas que conduzo', sorted(conduz, key=lambda v: -dias_na_etapa(v)), 'Nenhuma vaga sob sua responsabilidade.',
                      lambda v: linha('work_outline', '#b42318' if vaga_parada(v) else COR_RECR, f"{v['titulo']} • {v['area']}",
                                      f"{ETAPAS[v['etapa'] - 1]} há {dias_na_etapa(v)} dia(s) • próxima ação: {acao(v)}"
                                      + (f" • {preenchidas(v)}/{v['posicoes']} posição(ões)" if v['etapa'] >= E_SELECAO else ''),
                                      f"/?vaga_sel={v['id']}"), '/ats')
            if solic:
                secao('Minhas solicitações' if not escopo_depto(u) else 'Vagas do departamento', solic, '',
                      lambda v: linha('assignment', COR_SOLIC, f"{codigo(v)} • {v['titulo']}",
                                      f"{ETAPAS[v['etapa'] - 1]} • {SITUACOES[sit(v)]} • Responsável RH: {v['responsavel'] or 'a definir'}",
                                      f"/?vaga_sel={v['id']}"), '/solicitacoes')
            def r_ent(e):
                c = cand(e['cand_id'])
                v = vaga(c['vaga_id']) if c else None
                linha('event', COR_RECR, f"{fmt(e['data'])} {hhmm(e['inicio'])} • {c['nome'] if c else '—'}",
                      f"{e['tipo']} • {v['titulo'] if v else '—'} • {MODALIDADES.get(e.get('modalidade') or 'teams', '')}",
                      '/entrevistas?filtro=minhas')
            secao('Minhas próximas entrevistas', ents, 'Nenhuma entrevista em que você seja entrevistador.', r_ent,
                  '/entrevistas?filtro=minhas')
            if pend_par:
                secao('Pareceres que faltam', pend_par, '', lambda e: linha(
                    'rate_review', COR_RECR, f"{(cand(e['cand_id']) or {}).get('nome', '—')} • {fmt(e['data'])}", e['tipo'],
                    '/entrevistas?filtro=parecer'), '/entrevistas?filtro=parecer')
            if aprov:
                secao('Aprovações em acompanhamento', aprov, '', lambda v: linha(
                    'fact_check', COR_APROV, v['titulo'],
                    'Pendente: ' + ', '.join(a['papel'] for a in v['aprovacoes'] if not a['ok']), '/aprovacoes'), '/aprovacoes')
    corpo()
# ---------------------------------------------------------------------
# v0.21 — relatórios por período, calendário semanal e histórico com filtros
# ---------------------------------------------------------------------
def _data_ou(valor, padrao):
    try:
        return date.fromisoformat(valor) if valor else padrao
    except (TypeError, ValueError):
        return padrao
def _baixar_csv(linhas, nome):
    buf = io.StringIO()
    csv.writer(buf, delimiter=';').writerows(linhas)
    dados = buf.getvalue().encode('utf-8-sig')
    if hasattr(ui.download, 'content'):
        ui.download.content(dados, nome)
    else:
        ui.download(dados, nome)
def _media(xs):
    return f'{sum(xs) / len(xs):.0f} dias' if xs else '—'
@ui.page('/relatorios/periodo')
def pg_rel_periodo(de: str = '', ate: str = '', area: str = 'Todos'):
    """3.9: indicadores das vagas registradas no período (coorte por data de registro)."""
    if (r := guarda('relatorios')) is not None:
        return r
    holder = layout('relatorios', 'Recrutamento & Seleção | Relatório por período')
    st = dict(de=_data_ou(de, hoje() - timedelta(days=90)), ate=_data_ou(ate, hoje()),
              area=area if area in AREAS else 'Todos')
    def vagas_periodo():
        return [v for v in VG() if v.get('solicitacao') and st['de'] <= v['solicitacao'] <= st['ate']
                and (st['area'] == 'Todos' or v['area'] == st['area'])]
    def exportar_cands():
        if negar('relatorios'):
            return
        linhas = [['Candidato', 'E-mail', 'Vaga', 'Código', 'Departamento', 'Coluna', 'Status', 'Motivo da saída',
                   'Data da coluna', 'Proposta', 'Salário proposto', 'Início']]
        ids = {v['id'] for v in vagas_periodo()}
        for c in sorted((c for c in CS() if c['vaga_id'] in ids), key=lambda c: (c['vaga_id'], c['nome'])):
            v = vaga(c['vaga_id'])
            p = proposta(c) or {}
            linhas.append([c['nome'], email_cand(c), v['titulo'], codigo(v), v['area'], COLUNAS[c['col']][0],
                           STATUS_CAND.get(c.get('status') or ST_ATIVO, ''), c.get('motivo_saida') or '', fmt(c.get('data')),
                           STATUS_PROP.get(p.get('status'), '') if p else '',
                           moeda(p.get('salario')) if p.get('salario') is not None and pode('cand.dados', v) else '',
                           fmt(p.get('inicio')) if p.get('inicio') else ''])
        _baixar_csv(linhas, f"candidatos_{st['de']:%Y%m%d}_{st['ate']:%Y%m%d}.csv")
        registrar_acesso('exportacao', f"Candidatos: {len(linhas) - 1} registros ({fmt(st['de'])} a {fmt(st['ate'])})")
        log(f"Exportação de candidatos ({len(linhas) - 1} registros, {fmt(st['de'])} a {fmt(st['ate'])})")
    with titulo_secao('Relatório por período', 'Vagas registradas no período e o andamento das suas candidaturas.'):
        ui.button('Exportar candidatos (CSV)', icon='download', on_click=exportar_cands).props('outline no-caps color=indigo-7')
        ui.button('Voltar', icon='arrow_back', on_click=lambda: ui.navigate.to('/relatorios')).props('flat no-caps color=indigo-7')
    with ui.row().classes('w-full items-center gap-2 mt-2'):
        i_de = ui.input('De', value=st['de'].isoformat()).props('outlined dense type=date').classes('w-44')
        i_ate = ui.input('Até', value=st['ate'].isoformat()).props('outlined dense type=date').classes('w-44')
        s_area = ui.select(['Todos'] + AREAS, value=st['area'], label='Departamento').props('outlined dense').classes('w-48')
        def aplicar():
            st['de'], st['ate'] = _data_ou(i_de.value, st['de']), _data_ou(i_ate.value, st['ate'])
            if st['de'] > st['ate']:
                st['de'], st['ate'] = st['ate'], st['de']
            st['area'] = s_area.value or 'Todos'
            corpo.refresh()
        ui.button('Aplicar', icon='filter_alt', on_click=aplicar).props('unelevated no-caps color=indigo-9')
        for rot, dias in (('30 dias', 30), ('90 dias', 90), ('12 meses', 365)):
            ui.button(rot, on_click=lambda d=dias: (i_de.set_value((hoje() - timedelta(days=d)).isoformat()),
                                                    i_ate.set_value(hoje().isoformat()), aplicar())).props('flat dense no-caps color=indigo-7')
    @ui.refreshable
    def corpo():
        vs = vagas_periodo()
        ids = {v['id'] for v in vs}
        cs = [c for c in CS() if c['vaga_id'] in ids]
        concl = [v for v in vs if concluida(v) and v.get('conclusao')]
        with grade(None, 190).classes('mt-3'):
            kpi('assignment', COR_SOLIC, '#fff', 'Vagas registradas', len(vs), 'no período', lambda: None)
            kpi('emoji_events', COR_CONC, '#fff', 'Concluídas', len(concl), 'das registradas', lambda: None)
            kpi('cancel', '#b42318', '#fff', 'Canceladas', sum(cancelada(v) for v in vs), 'das registradas', lambda: None)
            kpi('schedule', COR_CONC, '#fff', 'Tempo médio até a conclusão',
                _media([(v['conclusao'] - v['solicitacao']).days for v in concl]), 'registro → conclusão', lambda: None)
            kpi('groups', COR_RECR, '#fff', 'Candidaturas', len(cs), 'nessas vagas', lambda: None)
        with ui.element('div').classes('w-full grid gap-3 mt-3').style('grid-template-columns:repeat(auto-fit,minmax(420px,1fr))'):
            # funil: quantos chegaram a cada coluna (o candidato reprovado fica na coluna em que parou)
            with ui.element('div').classes('card p-4'):
                ui.label('Taxa de passagem entre etapas do quadro').classes('font-bold')
                ui.label('Candidatos que chegaram a cada coluna, em todas as situações.').classes('muted text-xs mb-2')
                chegaram = [sum(1 for c in cs if c['col'] >= i) for i in range(len(COLUNAS))]
                if not cs:
                    ui.label('Sem candidaturas no período.').classes('muted text-[13px]')
                for i, (nome, _) in enumerate(COLUNAS):
                    if not cs:
                        break
                    taxa = '' if i == 0 else (f" • {chegaram[i] / chegaram[i - 1] * 100:.0f}% da etapa anterior" if chegaram[i - 1] else ' • —')
                    with ui.row().classes('w-full items-center no-wrap gap-2 mt-2'):
                        ui.label(nome).classes('text-[13px] w-36 shrink-0')
                        with ui.element('div').classes('flex-1'):
                            ui.element('div').classes('barra').style(
                                f"width:{chegaram[i] / max(chegaram[0], 1) * 100:.0f}%;min-width:{4 if chegaram[i] else 0}px;background:#2f6fde")
                        ui.label(f'{chegaram[i]}{taxa}').classes('text-[12px] w-48 text-right')
            # por departamento
            with ui.element('div').classes('card p-4'):
                ui.label('Por departamento').classes('font-bold mb-2')
                areas = sorted({v['area'] for v in vs})
                if not areas:
                    ui.label('Sem vagas no período.').classes('muted text-[13px]')
                else:
                    with ui.element('div').classes('w-full text-[13px]').style('display:grid;grid-template-columns:1.2fr repeat(4,1fr);gap:6px'):
                        for h in ('Departamento', 'Registradas', 'Concluídas', 'Canceladas', 'Tempo médio'):
                            ui.label(h).classes('th')
                        for a in areas:
                            va = [v for v in vs if v['area'] == a]
                            ca = [v for v in va if concluida(v) and v.get('conclusao')]
                            for val in (a, len(va), len(ca), sum(cancelada(v) for v in va),
                                        _media([(v['conclusao'] - v['solicitacao']).days for v in ca])):
                                ui.label(str(val))
            # saídas
            with ui.element('div').classes('card p-4'):
                ui.label('Reprovações e desistências por coluna').classes('font-bold mb-2')
                saidas = [c for c in cs if (c.get('status') or ST_ATIVO) != ST_ATIVO]
                if not saidas:
                    ui.label('Nenhuma no período.').classes('muted text-[13px]')
                for i, (nome, _) in enumerate(COLUNAS):
                    n_r = sum(1 for c in saidas if c['col'] == i and c.get('status') == ST_REPROVADO)
                    n_d = sum(1 for c in saidas if c['col'] == i and c.get('status') == ST_DESISTENTE)
                    if n_r or n_d:
                        ui.label(f'{nome}: {n_r} reprovado(s), {n_d} desistente(s)').classes('text-[13px] mt-1')
    corpo()
@ui.page('/entrevistas/semana')
def pg_semana(inicio: str = '', minhas: int = 0):
    """3.4: visão de agenda por semana (segunda a domingo)."""
    if (r := guarda(None)) is not None:
        return r
    holder = layout('entrevistas', 'Recrutamento & Seleção | Calendário da semana')
    base = _data_ou(inicio, hoje())
    st = dict(seg=base - timedelta(days=base.weekday()), minhas=bool(minhas))
    def ir(dias):
        st['seg'] = st['seg'] + timedelta(days=dias) if dias else hoje() - timedelta(days=hoje().weekday())
        corpo.refresh()
    with titulo_secao('Calendário da semana', 'Entrevistas de segunda a domingo.'):
        ui.button('Lista de entrevistas', icon='list', on_click=lambda: ui.navigate.to('/entrevistas')).props('flat no-caps color=indigo-7')
    with ui.row().classes('w-full items-center gap-2 mt-2'):
        ui.button(icon='chevron_left', on_click=lambda: ir(-7)).props('flat round color=indigo-7')
        ui.button('Esta semana', on_click=lambda: ir(0)).props('outline dense no-caps color=indigo-7')
        ui.button(icon='chevron_right', on_click=lambda: ir(7)).props('flat round color=indigo-7')
        sw = ui.switch('Só as minhas', value=st['minhas'])
        sw.on_value_change(lambda ev: (st.update(minhas=ev.value), corpo.refresh()))
    @ui.refreshable
    def corpo():
        seg, u = st['seg'], sessao()
        dom = seg + timedelta(days=6)
        ui.label(f"{seg:%d/%m} a {dom:%d/%m/%Y}").classes('font-bold mt-2')
        ents = [e for e in ES() if seg <= e['data'] <= dom
                and (not st['minhas'] or (u and u['id'] in (e.get('entrevistadores') or [])))]
        with ui.element('div').classes('w-full grid gap-2 mt-2').style('grid-template-columns:repeat(auto-fit,minmax(150px,1fr))'):
            for i in range(7):
                dia = seg + timedelta(days=i)
                do_dia = sorted((e for e in ents if e['data'] == dia), key=lambda e: hhmm(e['inicio']))
                destaque = 'border:2px solid #1e3a8a' if dia == hoje() else ''
                with ui.element('div').classes('card p-2 flex flex-col gap-2').style(f'min-height:160px;{destaque}'):
                    ui.label(f"{DIAS[i]} {dia:%d/%m}").classes('font-bold text-[13px]' + (' text-[#1e3a8a]' if dia == hoje() else ''))
                    if not do_dia:
                        ui.label('—').classes('muted text-xs')
                    for e in do_dia:
                        c = cand(e['cand_id'])
                        v = vaga(c['vaga_id']) if c else None
                        pres = (e.get('modalidade') or 'teams') == 'presencial'
                        with ui.element('div').classes('rounded p-2 text-[12px] cursor-pointer').style(
                                f"background:{'#fdf0dc' if pres else '#e3edfd'}").on(
                                'click', lambda c=c: ui.navigate.to(f"/ats?vaga_id={c['vaga_id']}") if c else None):
                            ui.label(f"{hhmm(e['inicio'])}–{hhmm(e['fim'])}").classes('font-bold')
                            ui.label(c['nome'] if c else '—')
                            ui.label(f"{e['tipo']} • {v['titulo'] if v else '—'}").classes('muted text-[11px]')
                            ui.label(('📍 ' + (e.get('local') or 'Presencial')) if pres else '💻 Teams').classes('text-[11px]')
                            if e.get('entrevistadores'):
                                ui.label(', '.join(nomes_entrevistadores(e))).classes('muted text-[11px]')
        if not ents:
            ui.label('Nenhuma entrevista nesta semana.').classes('muted text-sm mt-2')
    corpo()
@ui.page('/historico')
def pg_historico(vaga_id: int | None = None):
    """3.10: histórico completo (direto do MySQL) com filtro por período, usuário, vaga e texto."""
    if (r := guarda('historico')) is not None:
        return r
    holder = layout('relatorios', 'Recrutamento & Seleção | Histórico completo')
    vis = {v['id']: f"{codigo(v)} • {v['titulo']}" for v in sorted(VG(), key=lambda v: -v['id'])}
    st = dict(de=hoje() - timedelta(days=30), ate=hoje(), vaga=vaga_id if vaga_id in vis else None, autor=None, termo='', itens=[])
    with titulo_secao('Histórico completo', 'Todas as alterações gravadas, com filtros.'):
        ui.button('Exportar (CSV)', icon='download', on_click=lambda: exportar()).props('outline no-caps color=indigo-7')
        ui.button('Voltar', icon='arrow_back', on_click=lambda: ui.navigate.to('/relatorios')).props('flat no-caps color=indigo-7')
    with ui.row().classes('w-full items-center gap-2 mt-2'):
        i_de = ui.input('De', value=st['de'].isoformat()).props('outlined dense type=date').classes('w-40')
        i_ate = ui.input('Até', value=st['ate'].isoformat()).props('outlined dense type=date').classes('w-40')
        s_vaga = ui.select({None: 'Todas as vagas', **vis}, value=st['vaga'], label='Vaga', with_input=True).props('outlined dense').classes('w-72')
        s_aut = ui.select({None: 'Todos', **{x['nome']: x['nome'] for x in sorted(USUARIOS, key=lambda x: x['nome'])}},
                          value=None, label='Feito por').props('outlined dense').classes('w-52')
        i_txt = ui.input('Contém o texto').props('outlined dense clearable').classes('w-52')
        ui.button('Buscar', icon='search', on_click=lambda: buscar()).props('unelevated no-caps color=indigo-9')
    def buscar():
        de, ate = _data_ou(i_de.value, st['de']), _data_ou(i_ate.value, st['ate'])
        if de > ate:
            de, ate = ate, de
        if s_vaga.value:
            ids = {s_vaga.value}
        else:
            ids = set(vis) | ({0} if pode('admin.cadastros') else set())
            if sessao() and sessao()['perfil'] == 'DEV':
                ids = None
        try:
            st['itens'] = db.consultar_historico(de, ate, ids, (i_txt.value or '').strip(), s_aut.value or '')
        except Exception as erro:  # noqa: BLE001
            _avisar(f'Erro ao consultar o MySQL: {db.mensagem_erro(erro)}')
            return
        st['de'], st['ate'] = de, ate
        lista.refresh()
    def exportar():
        if not st['itens']:
            ui.notify('Faça uma busca antes de exportar.', type='warning')
            return
        _baixar_csv([['Quando', 'Vaga', 'Alteração']] + [[h['quando'].strftime('%d/%m/%Y %H:%M'), vis.get(h['vaga_id'], ''), h['txt']]
                                                          for h in st['itens']], f"historico_{st['de']:%Y%m%d}_{st['ate']:%Y%m%d}.csv")
    @ui.refreshable
    def lista():
        itens = st['itens']
        ui.label(f'{len(itens)} registro(s)' + (' — mostrando os 5.000 mais recentes' if len(itens) >= 5000 else '')).classes('muted text-xs mt-2')
        with ui.element('div').classes('card p-3 w-full mt-1'):
            if not itens:
                vazio('Nenhuma alteração encontrada com esses filtros.')
            for h in itens[:1000]:
                with ui.row().classes('w-full no-wrap items-start gap-2 py-1 border-b border-[#eef0f5]'):
                    ui.label(h['quando'].strftime('%d/%m/%Y %H:%M')).classes('muted text-[12px] w-32 shrink-0')
                    ui.label(vis.get(h['vaga_id'], '—' if h['vaga_id'] is None else 'Vaga não visível')).classes('text-[12px] w-56 shrink-0 truncate')
                    ui.label(h['txt']).classes('text-[13px]')
            if len(itens) > 1000:
                ui.label('Exibindo 1.000 na tela; o CSV traz todos os registros encontrados.').classes('muted text-xs mt-2')
    buscar()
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
    with titulo_secao('Registro de acessos', 'Quem entrou, quem tentou entrar e quem consultou ou exportou dados de candidatos.'):
        ui.button('Exportar (CSV)', icon='download', on_click=lambda: exportar()).props('outline no-caps color=indigo-7')
    with ui.row().classes('w-full items-center gap-2 mt-2'):
        i_de = ui.input('De', value=st['de'].isoformat()).props('outlined dense type=date').classes('w-40')
        i_ate = ui.input('Até', value=st['ate'].isoformat()).props('outlined dense type=date').classes('w-40')
        s_ev = ui.select({'': 'Todos os eventos', **EVENTOS_ACESSO}, value='', label='Evento').props('outlined dense').classes('w-56')
        i_txt = ui.input('E-mail ou detalhe contém').props('outlined dense clearable').classes('w-56')
        ui.button('Buscar', icon='search', on_click=lambda: buscar()).props('unelevated no-caps color=indigo-9')
        ui.space()
        n_min = ui.number('Encerrar sessão após (min)', value=minutos_sessao(), min=5, max=480, format='%d').props('outlined dense').classes('w-56')
        def salvar_min():
            v = str(min(480, max(5, int(n_min.value or 30))))
            try:
                db.salvar_parametros({'sessao_minutos': v})
            except Exception as erro:  # noqa: BLE001
                _avisar(f'Erro ao salvar no MySQL: {db.mensagem_erro(erro)}')
                return
            PARAM['sessao_minutos'] = v
            log(f'Tempo de sessão por inatividade alterado para {v} min')
            ui.notify('Tempo de sessão salvo. Vale a partir da próxima página aberta.', type='positive')
        ui.button('Salvar', on_click=salvar_min).props('flat no-caps color=indigo-7')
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
            _avisar(f'Erro ao consultar o MySQL: {db.mensagem_erro(erro)}')
            return
        st['de'], st['ate'] = de, ate
        lista.refresh()
    def exportar():
        if not st['itens']:
            ui.notify('Faça uma busca antes de exportar.', type='warning')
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
            kpi('login', COR_RECR, '#fff', 'Logins', sum(a['evento'] == 'login' for a in itens), 'no período', lambda: None)
            kpi('gpp_maybe', '#b42318', '#fff', 'Falhas / bloqueios', falhas, 'no período', lambda: None)
            kpi('visibility', COR_APROV, '#fff', 'Consultas a candidatos', sum(a['evento'] == 'consulta' for a in itens), 'no período', lambda: None)
            kpi('download', COR_SOLIC, '#fff', 'Exportações', sum(a['evento'] == 'exportacao' for a in itens), 'no período', lambda: None)
        with ui.element('div').classes('card p-3 w-full mt-3'):
            if not itens:
                vazio('Nenhum acesso encontrado com esses filtros.')
            for a in itens[:1000]:
                alerta = a['evento'] in ('login_falha', 'login_bloqueado')
                with ui.row().classes('w-full no-wrap items-start gap-2 py-1 border-b border-[#eef0f5]'):
                    ui.label(a['quando'].strftime('%d/%m/%Y %H:%M:%S')).classes('muted text-[12px] w-36 shrink-0')
                    ui.label(EVENTOS_ACESSO.get(a['evento'], a['evento'])).classes('text-[12px] w-40 shrink-0 font-semibold').style(
                        'color:#b42318' if alerta else '')
                    ui.label(nomes.get(a['usuario_id']) or a['email'] or '—').classes('text-[12px] w-52 shrink-0 truncate')
                    ui.label(a['detalhe']).classes('text-[12px] flex-1')
                    ui.label(a['ip']).classes('muted text-[11px] w-28 shrink-0 text-right')
            if len(itens) > 1000:
                ui.label('Exibindo 1.000 na tela; o CSV traz todos os registros encontrados.').classes('muted text-xs mt-2')
    buscar()
def dlg_historico(holder, v=None):
    if negar('historico', v):
        return
    ids = {x['id'] for x in VG()}
    d, card = novo_dialogo(holder, 'Histórico' + (f" — {v['titulo']}" if v else ''), 560)
    itens = [h for h in HISTORICO if (v is None and (h['vaga_id'] in ids or (h['vaga_id'] is None and pode('admin.cadastros'))))
             or (v is not None and h['vaga_id'] == v['id'])]
    with card:
        if not itens:
            vazio('Nenhuma alteração registrada.')
        with ui.column().classes('w-full gap-2 max-h-[60vh] overflow-y-auto'):
            for h in itens:
                with ui.row().classes('w-full no-wrap items-start'):
                    ui.icon('history', color='indigo-4')
                    with ui.column().classes('gap-0'):
                        ui.label(h['txt']).classes('text-[14px]')
                        ui.label(h['quando'].strftime('%d/%m/%Y %H:%M')).classes('muted text-xs')
        with ui.row().classes('w-full justify-end'):
            ui.button('Fechar', on_click=d.close).props('flat no-caps')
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
    prox = ETAPAS[etapa_ini]
    def go():
        if v not in VAGAS or v['etapa'] != etapa_ini:
            _avisar('A etapa desta vaga mudou enquanto a confirmação estava aberta. Nada foi alterado.', 'warning')
            depois(v['id'] if v in VAGAS else None)
            return
        if not pode_avancar(v)[0]:
            ui.notify(pode_avancar(v)[1], type='warning')
            return
        if mudar_etapa(v, v['etapa'] + 1):
            ui.notify(f"{v['titulo']} → {prox}", type='positive')
        depois(v['id'] if v in VAGAS else None)
    dlg_confirmar(holder, 'Avançar etapa', f"Mover {v['titulo']} de “{ETAPAS[v['etapa'] - 1]}” para “{prox}”?",
                  'Avançar', go)
def executar_acao(holder, v, depois, selecionar=None):
    """O que acontece ao clicar na próxima ação da vaga — o mesmo em todas as telas."""
    e = v['etapa']
    if not ativa(v) and not concluida(v):
        ui.notify(f"Vaga {SITUACOES[sit(v)].lower()}" + (f": {v['motivo_situacao']}" if v.get('motivo_situacao') else '')
                  + '. Use “Reativar vaga” no menu ··· para retomar.', type='warning', multi_line=True)
    elif e == E_PROPOSTA:
        ui.navigate.to('/aprovacoes')
    elif e == E_SELECAO:
        ui.navigate.to(f"/ats?vaga_id={v['id']}")
    elif e == E_CONCLUIDA:
        ui.notify('Processo concluído.')
    elif e <= E_VALIDACAO and not pode_avancar(v)[0]:
        if selecionar:
            selecionar(v['id'])
            ui.notify('Conclua o checklist no painel “Detalhes da solicitação”.', type='warning')
        else:
            ui.navigate.to(f"/?vaga_sel={v['id']}")
    else:
        tentar_avancar(holder, v, depois)
def rotulo_botao(v):
    if not ativa(v) and not concluida(v):
        return 'Reativar para continuar' if sit(v) == SIT_ESPERA else 'Vaga cancelada'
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
        ui.notify(f"{c['nome']} excluído(a).")
        depois()
    dlg_confirmar(holder, 'Excluir candidato',
                  f"Excluir {c['nome']} definitivamente? As entrevistas dele também serão apagadas.\n"
                  'Para manter o registro, use “Reprovar” ou “Registrar desistência”.', 'Excluir', go)
def mover_ui(c, col, depois):
    if negar('cand.gerenciar', vaga(c['vaga_id'])):
        return
    r = mover_cand(c, col)
    if r:
        ui.notify(f"{c['nome']} → {COLUNAS[col][0]}")
    if r is not None:
        depois()
def menu_candidato(holder, c, depois, no_painel=False, ficha=False):
    """Mesmo menu de ações do candidato no painel e na lista de candidatos."""
    with ui.menu():
        v = vaga(c['vaga_id'])
        if not ficha:
            ui.menu_item('Abrir ficha do candidato', lambda c=c: abrir_ficha(c))
        if cand_ativo(c):
            if c['col'] < COL_CONTRATADO:
                ui.menu_item(f"Mover para {COLUNAS[c['col'] + 1][0]}", lambda c=c: mover_ui(c, c['col'] + 1, depois))
            if c['col'] > 0:
                ui.menu_item(f"Voltar para {COLUNAS[c['col'] - 1][0]}", lambda c=c: mover_ui(c, c['col'] - 1, depois))
            ui.menu_item('Agendar entrevista', lambda c=c: dlg_entrevista(holder, depois, c))
            ui.menu_item('Entrevistas e pareceres', lambda c=c: dlg_pareceres_cand(holder, c, depois))
            if c['col'] >= COL_PROPOSTA:
                ui.menu_item('Proposta' + (f" ({STATUS_PROP[proposta(c)['status']]})" if proposta(c) else ''),
                             lambda c=c: dlg_proposta(holder, c, depois))
            ui.separator()
            ui.menu_item('Reprovar', lambda c=c: dlg_encerrar_cand(holder, c, ST_REPROVADO, depois))
            ui.menu_item('Registrar desistência', lambda c=c: dlg_encerrar_cand(holder, c, ST_DESISTENTE, depois))
        else:
            ui.menu_item('Reativar candidato', lambda c=c: reativar_cand_ui(c, depois))
        if not no_painel and v and v['etapa'] in RECRUTAMENTO and not cancelada(v):
            ui.menu_item('Abrir no painel da vaga', lambda c=c: ui.navigate.to(f"/ats?vaga_id={c['vaga_id']}"))
        ui.separator()
        ui.menu_item('Excluir definitivamente', lambda c=c: remover_cand(holder, c, depois))
def voltar_etapa(holder, v, depois):
    if negar('vaga.etapa', v):
        return
    if v['etapa'] <= E_RECEBIDA:
        return
    if cancelada(v):
        ui.notify('Vaga cancelada: reative antes de mudar a etapa.', type='warning')
        return
    etapa_ini = v['etapa']
    ant = ETAPAS[etapa_ini - 2]
    aviso = '\nO controle de aprovações da contratação será descartado.' if etapa_ini == E_PROPOSTA else ''
    def go():
        if v not in VAGAS or v['etapa'] != etapa_ini:
            _avisar('A etapa desta vaga mudou enquanto a confirmação estava aberta. Nada foi alterado.', 'warning')
            depois(v['id'] if v in VAGAS else None)
            return
        if mudar_etapa(v, v['etapa'] - 1, 'retorno manual'):
            ui.notify(f"{v['titulo']} voltou para {ant}.")
        depois(v['id'] if v in VAGAS else None)
    dlg_confirmar(holder, 'Voltar etapa', f"Retornar {v['titulo']} para “{ant}”?{aviso}", 'Voltar', go)
# =====================================================================
# PÁGINA 1 — Visão geral / Gestão de vagas
# =====================================================================
@ui.page('/')
def pg_geral(vaga_sel: int | None = None, etapa: int | None = None, status: str | None = None):
    if (r := guarda(None)) is not None:
        return r
    holder = layout('geral')
    if etapa is not None and not 1 <= etapa <= N_ETAPAS:
        etapa = None
    status = status if status in FILTROS_VAGA else ('Concluídas' if etapa == E_CONCLUIDA else 'Em andamento')
    st = dict(area='Todas', resp='Todos', status=status, etapa=etapa, pagina=1, busca='',
              sel=vaga_sel if vaga_visivel(vaga_sel or -1) else (max(VG(), key=lambda v: (v['solicitacao'], v['id']))['id'] if VG() else None))
    def atualizar(vid=None):
        if vid:
            st['sel'] = vid
        corpo.refresh()
    def set_(**kw):
        st.update(kw)
        corpo.refresh()
    @ui.refreshable
    def corpo():
        termo = st['busca'].lower()
        lista = [v for v in VG()
                 if (st['area'] == 'Todas' or v['area'] == st['area'])
                 and (st['resp'] == 'Todos' or v['responsavel'] == st['resp'])
                 and filtro_vaga(v, st['status'])
                 and (st['etapa'] is None or v['etapa'] == st['etapa'])
                 and (not termo or termo in f"{v['titulo']} {v['area']} {codigo(v)}".lower())]
        lista.sort(key=lambda v: (v['solicitacao'], v['id']), reverse=True)
        porpag = 6
        paginas = max(1, -(-len(lista) // porpag))
        st['pagina'] = min(st['pagina'], paginas)
        pag = lista[(st['pagina'] - 1) * porpag: st['pagina'] * porpag]
        sel = vaga_visivel(st['sel'])
        conta = lambda f: sum(1 for v in VG() if f(v))
        h = hoje()
        mes = lambda v: v['conclusao'] and v['conclusao'].month == h.month and v['conclusao'].year == h.year
        with ui.element('div').classes('w-full grid gap-4 grid-cols-1 xl:grid-cols-[minmax(0,1fr)_330px]'):
            with ui.column().classes('min-w-0 gap-4'):
                titulo_secao('Visão geral',
                             'Do registro da requisição aprovada à contratação: acompanhe todas as vagas em um só lugar.',
                             ('Registrar solicitação', lambda: dlg_vaga(holder, atualizar)) if pode('vaga.criar') else None)
                with grade(None, 160):
                    # mesma ordem e mesmas cores do menu lateral
                    kpi('assignment', COR_SOLIC, '#fff', 'Novas solicitações',
                        conta(lambda v: v['etapa'] <= E_VALIDACAO and em_andamento(v)), 'Ver solicitações', '/solicitacoes')
                    kpi('work_outline', COR_RECR, '#fff', 'Em recrutamento',
                        conta(lambda v: v['etapa'] in (E_ABERTURA, E_SELECAO) and em_andamento(v)), 'Ver vagas em andamento', '/ats')
                    kpi('fact_check', COR_APROV, '#fff', 'Aprovações da contratação',
                        conta(lambda v: v['etapa'] == E_PROPOSTA and em_andamento(v)), 'Ver aprovações', '/aprovacoes')
                    kpi('check_circle', COR_CONC, '#fff', 'Concluídas no mês', conta(mes),
                        'Ver concluídas', lambda: set_(etapa=None, status='Concluídas', pagina=1), ativo=st['status'] == 'Concluídas')
                    kpi('pause_circle', '#9a6700', '#fff', 'Em espera', conta(lambda v: filtro_vaga(v, 'Em espera')),
                        'Ver em espera', lambda: set_(etapa=None, status='Em espera', pagina=1), ativo=st['status'] == 'Em espera')
                with ui.element('div').classes('card p-4 w-full'):
                    with ui.row().classes('w-full items-center'):
                        ui.label('Etapas do processo').classes('font-bold')
                        ui.space()
                        ui.label('Clique em uma etapa para filtrar a tabela (vagas canceladas não entram na contagem)').classes('muted text-xs')
                    with ui.element('div').classes('w-full mt-3 grid gap-1').style(f'grid-template-columns:repeat({N_ETAPAS},minmax(70px,1fr))'):
                        for i, nome in enumerate(ETAPAS, 1):
                            bg, fg = NUM_COR[i - 1]
                            q = conta(lambda v, i=i: v['etapa'] == i and not cancelada(v))
                            with ui.column().classes('etapa-btn items-center gap-1').style(
                                    'background:#eef0ff;outline:2px solid #c7c9f7' if st['etapa'] == i else '').on(
                                    'click', lambda i=i: set_(etapa=None if st['etapa'] == i else i, pagina=1,
                                                              status='Concluídas' if i == E_CONCLUIDA else 'Em andamento')):
                                ui.label(str(i)).classes('num').style(f'background:{bg};color:{fg}')
                                ui.label(nome).classes('text-[13px] text-center leading-tight')
                                ui.label(f'{q} vaga{"s" if q != 1 else ""}').classes('muted text-[11px]')
                with ui.element('div').classes('card p-4 w-full'):
                    with ui.row().classes('w-full items-center gap-2'):
                        ui.label('Todas as vagas').classes('text-xl font-bold')
                        ui.space()
                        ui.select(['Todas'] + AREAS, value=st['area'], label='Departamento',
                                  on_change=lambda e: set_(area=e.value, pagina=1)).props('outlined dense').classes('w-36')
                        ui.select(['Todos'] + RESPONSAVEIS, value=st['resp'], label='Responsável',
                                  on_change=lambda e: set_(resp=e.value, pagina=1)).props('outlined dense').classes('w-36')
                        ui.select(FILTROS_VAGA, value=st['status'], label='Situação',
                                  on_change=lambda e: set_(status=e.value, pagina=1)).props('outlined dense').classes('w-36')
                    if st['etapa'] or st['busca']:
                        with ui.row().classes('items-center gap-2 mt-2'):
                            if st['etapa']:
                                ui.chip(f"Etapa: {ETAPAS[st['etapa'] - 1]}", removable=True, color='indigo-1',
                                        on_value_change=lambda: set_(etapa=None)).props('dense')
                            if st['busca']:
                                ui.chip(f"Busca: {st['busca']}", removable=True, color='indigo-1',
                                        on_value_change=lambda: (busca.set_value(''), set_(busca=''))).props('dense')
                    g = tabela(['Vaga / Departamento', 'Registro ↓', 'Etapa atual', 'Responsável RH', 'Candidatos', 'Próxima ação', ''],
                               '2.3fr 1fr 1.7fr 1.1fr .8fr 1.3fr 44px')
                    with g:
                        for v in pag:
                            n = len(ativos_da_vaga(v['id']))
                            clique = lambda v=v: set_(sel=v['id'])
                            with ui.element('div').classes('contents row-hover' + (' rowsel' if v['id'] == st['sel'] else '')):
                                with ui.element('div').classes('td gap-2 cursor-pointer').on('click', clique):
                                    ui.icon(ICONES.get(v['area'], 'work_outline')).classes('text-[#45435e]')
                                    ui.label(f"{v['titulo']} • {v['area']}").classes('line-through muted' if cancelada(v) else '')
                                ui.label(fmt(v['solicitacao'])).classes('td cursor-pointer').on('click', clique)
                                with ui.element('div').classes('td cursor-pointer gap-1 flex-wrap').on('click', clique):
                                    pill(v['etapa'])
                                    sit_pill(v)
                                ui.label(v['responsavel'] or 'A definir').classes('td cursor-pointer').on('click', clique)
                                ui.label(str(n) if v['etapa'] >= E_ABERTURA else '—').classes('td justify-center cursor-pointer').on('click', clique)
                                if concluida(v) or cancelada(v):
                                    ui.label(acao(v)).classes('td muted')
                                else:
                                    ui.label(f'{acao(v)} →').classes('td link').on(
                                        'click', lambda v=v: (set_(sel=v['id']), executar_acao(holder, v, atualizar, atualizar)))
                                with ui.element('div').classes('td'):
                                    with ui.button(icon='more_horiz').props('flat dense round'):
                                        with ui.menu():
                                            ui.menu_item('Ver detalhes', lambda v=v: set_(sel=v['id']))
                                            ui.menu_item('Editar solicitação', lambda v=v: dlg_vaga(holder, atualizar, v))
                                            if ativa(v) and not concluida(v):
                                                ui.menu_item('Avançar etapa', lambda v=v: tentar_avancar(holder, v, atualizar))
                                            if v['etapa'] == E_PROPOSTA and ativa(v):
                                                ui.menu_item('Aprovações da contratação', lambda: ui.navigate.to('/aprovacoes'))
                                            if v['etapa'] > E_RECEBIDA and not cancelada(v):
                                                ui.menu_item('Voltar etapa', lambda v=v: voltar_etapa(holder, v, atualizar))
                                            if v['etapa'] in RECRUTAMENTO and not cancelada(v):
                                                ui.menu_item('Abrir painel de recrutamento',
                                                             lambda v=v: ui.navigate.to(f"/ats?vaga_id={v['id']}"))
                                            ui.separator()
                                            itens_situacao(holder, v, atualizar)
                                            ui.menu_item('Ver histórico', lambda v=v: dlg_historico(holder, v))
                    if not pag:
                        vazio('Nenhuma vaga para os filtros selecionados.')
                    with ui.row().classes('w-full items-center mt-2'):
                        ui.label(f'Exibindo {len(pag)} de {len(lista)} vagas.').classes('muted text-[13px]')
                        ui.space()
                        ui.button(icon='chevron_left', on_click=lambda: set_(pagina=st['pagina'] - 1)).props(
                            'flat dense' + (' disable' if st['pagina'] == 1 else ''))
                        for p in range(1, paginas + 1):
                            ui.button(str(p), on_click=lambda p=p: set_(pagina=p)).props(
                                'dense ' + ('unelevated color=indigo-1 text-color=indigo-9' if p == st['pagina'] else 'flat'))
                        ui.button(icon='chevron_right', on_click=lambda: set_(pagina=st['pagina'] + 1)).props(
                            'flat dense' + (' disable' if st['pagina'] == paginas else ''))
                with ui.element('div').classes('card p-4 w-full'):
                    ui.label('Ações prioritárias').classes('font-bold')
                    with grade(None, 220).classes('mt-2'):
                        for ic, cor, n, txt, dest in [
                                ('person_search', COR_RECR, sum(c['col'] == 0 for c in CS_ativos()), 'candidatos aguardando triagem', '/candidatos?col=0'),
                                ('event', COR_RECR, len(entrevistas_semana()), 'entrevistas nesta semana', '/entrevistas?filtro=semana'),
                                ('link_off', COR_APROV, sum(1 for e in entrevistas_futuras() if not e['teams']), 'entrevistas sem link do Teams', '/entrevistas?filtro=semlink')]:
                            with ui.row().classes('card kpi p-3 items-center no-wrap').on('click', lambda d=dest: ui.navigate.to(d)):
                                with ui.element('div').classes('icbox').style(f'background:{cor}1f;width:40px;height:40px'):
                                    ui.icon(ic).style(f'color:{cor}')
                                ui.label(str(n)).classes('text-[26px] font-bold')
                                ui.label(txt).classes('muted text-[13px] flex-1')
                                ui.icon('chevron_right').classes('muted')
            # ---------- painel de detalhes
            with ui.element('div').classes('card p-5 self-start w-full'):
                with ui.row().classes('w-full items-center'):
                    ui.label('Detalhes da solicitação').classes('text-xl font-bold')
                    ui.space()
                    if sel:
                        with ui.button(icon='more_horiz').props('flat dense round'):
                            with ui.menu():
                                ui.menu_item('Editar solicitação', lambda: dlg_vaga(holder, atualizar, sel))
                                if not cancelada(sel):
                                    ui.menu_item('Voltar etapa', lambda: voltar_etapa(holder, sel, atualizar))
                                itens_situacao(holder, sel, atualizar)
                                ui.menu_item('Ver histórico', lambda: dlg_historico(holder, sel))
                if not sel:
                    vazio('Selecione uma vaga na tabela.')
                    return
                with ui.row().classes('w-full items-center mt-3 gap-1'):
                    ui.label(codigo(sel)).classes('muted')
                    ui.space()
                    pill(sel['etapa'])
                    sit_pill(sel)
                ui.label(sel['titulo']).classes('text-[24px] font-bold leading-tight')
                if not ativa(sel) and not concluida(sel):
                    bg, fg, ic = COR_SIT[sit(sel)]
                    with ui.row().classes('w-full items-center no-wrap gap-2 p-2 rounded mt-2').style(f'background:{bg};color:{fg}'):
                        ui.icon(ic)
                        ui.label(f"{SITUACOES[sit(sel)]}" + (f": {sel['motivo_situacao']}" if sel.get('motivo_situacao') else '')
                                 ).classes('text-[13px] flex-1')
                        if pode('vaga.etapa', sel):
                            ui.button('Reativar', on_click=lambda: dlg_situacao(holder, sel, SIT_ATIVA, atualizar)).props(
                                'flat dense no-caps').style(f'color:{fg}')
                ui.linear_progress(value=sel['etapa'] / N_ETAPAS, show_value=False, color='indigo-6').classes('mt-2 rounded')
                ui.label(f"Etapa {sel['etapa']} de {N_ETAPAS}").classes('muted text-xs')
                with ui.element('div').classes('grid gap-y-2 gap-x-2 mt-3 text-sm').style('grid-template-columns:150px 1fr'):
                    for k, val in [('Departamento:', sel['area']), ('Solicitante:', sel['solicitante']),
                                   ('Registrada em:', fmt(sel['solicitacao'])), ('Motivo:', sel['motivo']),
                                   ('Posições:', f"{preenchidas(sel)} de {sel['posicoes']} preenchida(s)"), ('Responsável RH:', sel['responsavel'] or 'A definir'),
                                   ('Local:', sel['local']), ('Início do recrutamento:', fmt(sel['inicio'])),
                                   ('Contrato:', TIPOS_CONTRATO.get(sel.get('tipo_contrato'), 'A definir')),
                                   ('Prioridade:', PRIORIDADES.get(sel.get('prioridade') or 'normal', 'Normal')),
                                   ('Prazo desejado:', fmt(sel.get('prazo'))), ('Faixa salarial:', faixa(sel))]:
                        ui.label(k).classes('muted')
                        ui.label(str(val))
                if sel['descricao']:
                    ui.label(sel['descricao']).classes('text-[13px] mt-2 p-2 rounded').style('background:#f7f7fb')
                ui.button(f"Observações da equipe ({len(obs_da_vaga(sel))})", icon='forum',
                          on_click=lambda: dlg_obs_vaga(holder, sel, atualizar)).props('flat dense no-caps color=indigo-7').classes('mt-2')
                ui.separator().classes('my-4')
                ui.label('Preparação da abertura').classes('font-bold')
                def marcar(i, valor):
                    if negar('vaga.checklist', sel):
                        atualizar()
                        return
                    if sel['etapa'] >= E_SELECAO or sel['checklist'][i] == valor or cancelada(sel):
                        atualizar()  # tela desatualizada: outra pessoa já mudou a vaga
                        return
                    sel['checklist'][i] = valor
                    if gravar('vaga', sel):
                        log(f"{sel['titulo']}: “{CHECK[i]}” {'concluído' if valor else 'reaberto'}", sel['id'])
                    else:
                        atualizar()
                for i, item in enumerate(CHECK):
                    ui.checkbox(item, value=sel['checklist'][i], on_change=lambda e, i=i: marcar(i, e.value)).props(
                        'color=indigo-7' + (' disable' if sel['etapa'] >= E_SELECAO or cancelada(sel) or not pode('vaga.checklist', sel) else ''))
                if sel['etapa'] <= E_VALIDACAO:
                    ui.label('Os 3 primeiros itens são obrigatórios para iniciar o alinhamento e a abertura.').classes('muted text-xs')
                parada = concluida(sel) or not ativa(sel)
                ui.button(rotulo_botao(sel), icon='arrow_forward',
                          on_click=lambda: executar_acao(holder, sel, atualizar, atualizar)
                          ).props('no-caps unelevated color=indigo-7' + (' disable' if parada else '')).classes('w-full mt-3')
                if sel['etapa'] in (E_SELECAO, E_PROPOSTA) and ativa(sel):
                    ui.button('Avançar etapa da vaga', icon='skip_next',
                              on_click=lambda: tentar_avancar(holder, sel, atualizar)).props(
                        'no-caps outline color=indigo-7').classes('w-full mt-2')
                if sel['etapa'] == E_ABERTURA and not cancelada(sel):
                    ui.button('Abrir painel da vaga', icon='view_kanban',
                              on_click=lambda: ui.navigate.to(f"/ats?vaga_id={sel['id']}")).props(
                        'no-caps outline color=indigo-7').classes('w-full mt-2')
                ui.button('Ver histórico', on_click=lambda: dlg_historico(holder, sel)).props(
                    'no-caps outline color=indigo-7').classes('w-full mt-2')
    with ui.column().classes('w-full gap-3'):
        with ui.row().classes('w-full'):
            busca = ui.input(placeholder='Buscar vaga, departamento ou código REQ...',
                             on_change=lambda e: set_(busca=(e.value or '').strip(), pagina=1)).props(
                'outlined dense clearable debounce=300').classes('w-full max-w-md bg-white')
            with busca.add_slot('prepend'):
                ui.icon('search')
        corpo()
# =====================================================================
# PÁGINA — Solicitações de vaga
# =====================================================================
@ui.page('/solicitacoes')
def pg_solicitacoes():
    if (r := guarda(None)) is not None:
        return r
    holder = layout('solicitacoes')
    st = dict(aba=E_RECEBIDA)
    def atualizar(_=None):
        corpo.refresh()
    @ui.refreshable
    def corpo():
        titulo_secao('Solicitações de vaga', 'Requisições já aprovadas no Approvals, em análise pelo RH. '
                     'Depois da validação, a vaga segue para Vagas em andamento.',
                     ('Registrar solicitação', lambda: dlg_vaga(holder, atualizar)) if pode('vaga.criar') else None)
        with ui.row().classes('gap-2'):
            for n in (E_RECEBIDA, E_VALIDACAO):
                q = sum(v['etapa'] == n and em_andamento(v) for v in VG())
                ui.button(f'{n}. {ETAPAS[n - 1]} ({q})', on_click=lambda n=n: (st.update(aba=n), corpo.refresh())).props(
                    'no-caps rounded ' + ('unelevated color=indigo-7' if st['aba'] == n else 'outline color=indigo-7'))
            q3 = sum(v['etapa'] == E_ABERTURA and em_andamento(v) for v in VG())
            ui.button(f'{E_ABERTURA}. {ETAPAS[E_ABERTURA - 1]} ({q3})', on_click=lambda: ui.navigate.to('/ats')).props(
                'no-caps rounded flat color=grey-8 icon-right=arrow_forward')
        lista = sorted((v for v in VG() if v['etapa'] == st['aba'] and em_andamento(v)),
                       key=lambda v: (not ativa(v), v['solicitacao']), reverse=False)
        lista.sort(key=lambda v: (not ativa(v), -v['solicitacao'].toordinal()))
        if not lista:
            with ui.element('div').classes('card w-full'):
                vazio('Nenhuma solicitação nesta etapa.')
            return
        with grade(None, 330):
            for v in lista:
                feitos = sum(v['checklist'][:3])
                with ui.element('div').classes('card p-4 flex flex-col gap-2' + ('' if ativa(v) else ' opacity-80')):
                    with ui.row().classes('w-full items-center no-wrap'):
                        with ui.element('div').classes('icbox').style('background:#eef0ff;width:40px;height:40px'):
                            ui.icon(ICONES.get(v['area'], 'work_outline'), color='indigo-6')
                        with ui.column().classes('gap-0 flex-1'):
                            ui.label(v['titulo']).classes('font-bold text-[16px]')
                            ui.label(f"{codigo(v)} • {v['area']}").classes('muted text-xs')
                        sit_pill(v)
                    with ui.element('div').classes('grid text-[13px] gap-1').style('grid-template-columns:120px 1fr'):
                        for k, val in [('Solicitante', v['solicitante']), ('Registrada em', fmt(v['solicitacao'])),
                                       ('Motivo', v['motivo']), ('Responsável RH', v['responsavel'] or 'A definir')]:
                            ui.label(k).classes('muted')
                            ui.label(val)
                    ui.label(f'Checklist obrigatório: {feitos}/3').classes('text-xs muted')
                    ui.linear_progress(value=feitos / 3, show_value=False, color='indigo-5')
                    with ui.row().classes('w-full justify-end gap-1 mt-1'):
                        ui.button('Detalhes', on_click=lambda v=v: ui.navigate.to(f"/?vaga_sel={v['id']}")).props('flat no-caps dense color=indigo-7')
                        ui.button('Editar', on_click=lambda v=v: dlg_vaga(holder, atualizar, v)).props('flat no-caps dense color=indigo-7')
                        if ativa(v):
                            ui.button(rotulo_botao(v), icon='arrow_forward', on_click=lambda v=v: executar_acao(holder, v, atualizar)).props(
                                'no-caps dense unelevated color=indigo-7')
                        elif pode('vaga.etapa', v):
                            ui.button('Reativar', icon='play_arrow', on_click=lambda v=v: dlg_situacao(holder, v, SIT_ATIVA, atualizar)).props(
                                'no-caps dense outline color=indigo-7')
    with ui.column().classes('w-full gap-4'):
        corpo()
# =====================================================================
# PÁGINA 2 — Vagas em andamento / Painel de recrutamento (ATS)
# =====================================================================
@ui.page('/ats')
def pg_ats(vaga_id: int | None = None):
    if (r := guarda(None)) is not None:
        return r
    holder = layout('andamento')
    registrar_acesso('consulta', 'Painel da vaga' + (f' {codigo(vaga(vaga_id))}' if vaga_id and vaga(vaga_id) else ''))
    st = dict(depto='Todos', resp='Todos', vaga=vaga_id, arrastando=None, ver_encerrados=False)
    def abertas():
        return [v for v in sorted(VG(), key=lambda v: (not ativa(v), v['etapa'], -v['id']))
                if v['etapa'] in RECRUTAMENTO and not cancelada(v)
                and (st['depto'] == 'Todos' or v['area'] == st['depto'])
                and (st['resp'] == 'Todos' or v['responsavel'] == st['resp'])]
    def atualizar(vid=None):
        if vid:
            st['vaga'] = vid
        corpo.refresh()
        lateral.refresh()
    def mover(c, col):
        v = vaga(c['vaga_id'])
        if v and not ativa(v):
            ui.notify('Vaga em espera: reative a vaga para mover candidatos.', type='warning')
            atualizar()
            return
        mover_ui(c, col, atualizar)
    def soltar(col):
        c = cand(st['arrastando'] or -1)
        st['arrastando'] = None
        if c:
            mover(c, col)
    @ui.refreshable
    def corpo():
        lista = abertas()
        ids = [v['id'] for v in lista]
        if st['vaga'] not in ids:
            if st['vaga'] and st['vaga'] == vaga_id and vaga(st['vaga']):
                ui.notify(f"{vaga(st['vaga'])['titulo']} não está em recrutamento (etapas {E_ABERTURA} a {E_PROPOSTA}, não cancelada).", type='warning')
            st['vaga'] = ids[0] if ids else None
        atual = vaga(st['vaga']) if st['vaga'] else None
        ativos = sum(1 for c in CS_ativos() if c['vaga_id'] in ids and c['col'] < COL_CONTRATADO)
        ent_sem = sum(1 for e in entrevistas_semana() if cand(e['cand_id']) and cand(e['cand_id'])['vaga_id'] in ids)
        with ui.row().classes('w-full items-end gap-3'):
            with ui.column().classes('gap-0'):
                ui.label('Vagas em andamento').classes('text-[28px] font-bold')
                ui.label('Painel de recrutamento: candidatos ativos de cada vaga aberta, por etapa da candidatura.').classes('muted')
            ui.space()
            ui.select(['Todos'] + AREAS, value=st['depto'], label='Departamento',
                      on_change=lambda e: (st.update(depto=e.value), atualizar())).props('outlined dense').classes('w-40 bg-white')
            ui.select(['Todos'] + RESPONSAVEIS, value=st['resp'], label='Responsável',
                      on_change=lambda e: (st.update(resp=e.value), atualizar())).props('outlined dense').classes('w-40 bg-white')
            if pode('cand.gerenciar'):
                ui.button('Selecionar candidatos', icon='person_search',
                          on_click=lambda: dlg_selecionar_cand(holder, atualizar, st['vaga'])).props('no-caps unelevated color=indigo-7')
        with grade(None, 200):
            kpi('work_outline', COR_RECR, '#fff', 'Vagas em recrutamento', len(lista), 'Ver na visão geral', '/')
            kpi('groups', COR_RECR, '#fff', 'Candidatos ativos', ativos, 'Ver candidatos', '/candidatos')
            kpi('event', COR_RECR, '#fff', 'Entrevistas na semana', ent_sem, 'Ver agenda', '/entrevistas?filtro=semana')
            kpi('schedule', COR_CONC, '#fff', 'Tempo médio de contratação', tempo_medio(), 'Ver relatório', '/relatorios')
        with ui.element('div').classes('card p-4 w-full'):
            if not atual:
                vazio('Nenhuma vaga em recrutamento para os filtros selecionados.')
                return
            cs = ativos_da_vaga(atual['id'])
            encerrados = [c for c in cands_da_vaga(atual['id']) if not cand_ativo(c)]
            with ui.row().classes('w-full items-center gap-2'):
                with ui.column().classes('gap-0'):
                    ui.label(atual['titulo']).classes('text-[20px] font-bold')
                    ui.label(f"{codigo(atual)}  |  {atual['area']}  |  {atual['local']}  |  Publicada em {fmt(atual['publicada'])}").classes('muted text-[13px]')
                pill(atual['etapa'])
                sit_pill(atual)
                ui.space()
                ui.select({v['id']: f"{v['titulo']} • {v['area']}" + ('' if ativa(v) else ' (em espera)') for v in lista},
                          value=atual['id'], label='Trocar vaga', on_change=lambda e: atualizar(e.value)).props('outlined dense').classes('w-64')
                ui.label('Ver detalhes da vaga  →').classes('link').on('click', lambda: ui.navigate.to(f"/?vaga_sel={atual['id']}"))
                with ui.button(icon='more_horiz').props('flat dense round'):
                    with ui.menu():
                        if ativa(atual):
                            ui.menu_item('Selecionar candidatos cadastrados', lambda: dlg_selecionar_cand(holder, atualizar, atual['id']))
                            ui.menu_item(f"Avançar vaga para {ETAPAS[atual['etapa']]}", lambda: tentar_avancar(holder, atual, atualizar))
                        ui.menu_item('Voltar etapa da vaga', lambda: voltar_etapa(holder, atual, atualizar))
                        ui.separator()
                        itens_situacao(holder, atual, atualizar)
                        ui.menu_item('Ver histórico', lambda: dlg_historico(holder, atual))
            if not ativa(atual):
                bg, fg, ic = COR_SIT[sit(atual)]
                with ui.row().classes('w-full items-center no-wrap gap-2 p-2 rounded mt-2').style(f'background:{bg};color:{fg}'):
                    ui.icon(ic)
                    ui.label('Vaga em espera' + (f": {atual['motivo_situacao']}" if atual.get('motivo_situacao') else '')
                             + '. Os candidatos ficam congelados até a reativação.').classes('text-[13px] flex-1')
                    if pode('vaga.etapa', atual):
                        ui.button('Reativar', on_click=lambda: dlg_situacao(holder, atual, SIT_ATIVA, atualizar)).props('flat dense no-caps').style(f'color:{fg}')
            ui.label('Arraste os cartões entre as colunas ou use o menu ··· de cada candidato. '
                     'Reprovados e desistentes saem do quadro e ficam em “Encerrados”.').classes('muted text-xs mt-1')
            with ui.element('div').classes('w-full overflow-x-auto'):
                with ui.element('div').classes('grid gap-3 mt-3 min-w-[900px]').style('grid-template-columns:repeat(5,minmax(0,1fr))'):
                    for i, (nome, cor) in enumerate(COLUNAS):
                        col_cs = [c for c in cs if c['col'] == i]
                        with ui.column().classes('kcol gap-2') as coluna:
                            coluna.on('dragover.prevent', lambda: None)
                            coluna.on('drop', lambda i=i: soltar(i))
                            with ui.row().classes('w-full items-center rounded-md px-3 py-2').style(f'background:{cor}'):
                                ui.label(nome).classes('font-semibold text-[14px]')
                                ui.space()
                                ui.label(str(len(col_cs))).classes('text-[13px] font-semibold')
                            for c in col_cs:
                                with ui.element('div').classes('card kcard p-3 w-full').props('draggable=true') as kc:
                                    kc.on('dragstart', lambda c=c: st.update(arrastando=c['id']))
                                    with ui.row().classes('items-start no-wrap gap-2 w-full'):
                                        avatar(c['nome'])
                                        with ui.column().classes('gap-0 flex-1 min-w-0'):
                                            ui.label(c['nome']).classes('font-semibold text-[13px] link').on('click', lambda c=c: abrir_ficha(c))
                                            ui.label(('Inscrito em ' if i == 0 else 'Atualizado em ') + fmt(c['data'])).classes('muted text-[11px]')
                                        with ui.button(icon='more_horiz').props('flat dense round size=sm'):
                                            menu_candidato(holder, c, atualizar, no_painel=True)
                                    with ui.row().classes('gap-0'):
                                        for t in c['tags']:
                                            ui.label(t).classes('tag')
                            if not col_cs:
                                ui.label('Solte um candidato aqui').classes('muted text-xs w-full text-center py-6')
            if encerrados:
                with ui.row().classes('w-full items-center mt-3 cursor-pointer').on(
                        'click', lambda: (st.update(ver_encerrados=not st['ver_encerrados']), corpo.refresh())):
                    ui.icon('expand_less' if st['ver_encerrados'] else 'expand_more', color='grey-7')
                    ui.label(f'Encerrados ({len(encerrados)}): reprovados e desistentes').classes('font-semibold text-[14px]')
                if st['ver_encerrados']:
                    with grade(None, 260).classes('mt-2'):
                        for c in encerrados:
                            with ui.row().classes('card p-3 items-center no-wrap gap-2 opacity-80'):
                                avatar(c['nome'])
                                with ui.column().classes('gap-0 flex-1 min-w-0'):
                                    ui.label(c['nome']).classes('font-semibold text-[13px] link').on('click', lambda c=c: abrir_ficha(c))
                                    ui.label(f"Estava em {COLUNAS[c['col']][0]} • {fmt(c['data'])}").classes('muted text-[11px]')
                                    if c.get('motivo_saida'):
                                        ui.label(c['motivo_saida']).classes('muted text-[11px]')
                                status_pill_cand(c)
                                with ui.button(icon='more_horiz').props('flat dense round size=sm'):
                                    menu_candidato(holder, c, atualizar, no_painel=True)
    @ui.refreshable
    def lateral():
        with ui.element('div').classes('card p-4 w-full'):
            with ui.row().classes('w-full items-center'):
                ui.label('Próximas entrevistas da vaga').classes('text-[18px] font-bold')
                ui.space()
                ui.label('Ver agenda →').classes('link').on('click', lambda: ui.navigate.to('/entrevistas'))
            prox = [e for e in entrevistas_futuras() if cand(e['cand_id']) and cand(e['cand_id'])['vaga_id'] == st['vaga']][:3]
            if not prox:
                vazio('Nenhuma entrevista agendada para esta vaga.')
            for e in prox:
                c = cand(e['cand_id'])
                with ui.row().classes('card p-3 mt-3 w-full no-wrap items-start'):
                    with ui.column().classes('items-center gap-0 rounded-md px-2 py-1').style('background:#eef0f7'):
                        ui.label(DIAS[e['data'].weekday()]).classes('muted text-[11px]')
                        ui.label(str(e['data'].day)).classes('text-[20px] font-bold leading-tight')
                        ui.label(MESES[e['data'].month - 1]).classes('muted text-[11px]')
                    with ui.column().classes('gap-0 flex-1 min-w-0'):
                        ui.label(c['nome'] if c else '—').classes('font-semibold text-[13px]')
                        ui.label(f"{e['inicio']} – {e['fim']}").classes('text-[13px]')
                        ui.label(e['tipo']).classes('muted text-[13px]')
                        ui.button('Entrar no Teams', on_click=lambda e=e: entrar_teams(e)).props(
                            'no-caps outline dense color=indigo-7').classes('mt-2')
        atual = vaga(st['vaga']) if st['vaga'] else None
        with ui.element('div').classes('card p-4 w-full mt-4'):
            with ui.row().classes('w-full items-center'):
                ui.label('Aprovações da contratação').classes('text-[18px] font-bold')
                ui.space()
                if atual and atual['etapa'] == E_PROPOSTA:
                    ui.label('Abrir controle →').classes('link').on('click', lambda: ui.navigate.to('/aprovacoes'))
            if atual and atual['aprovacoes']:
                fluxo(atual)
            else:
                ui.label('O controle começa quando a vaga chega em “Proposta e aprovações”.').classes('muted text-[13px] mt-2')
        with ui.row().classes('card p-4 w-full no-wrap mt-4 kpi').style('background:#f1f0fd').on(
                'click', lambda: ui.navigate.to('/relatorios')):
            with ui.element('div').classes('icbox').style('background:#e4e1fb'):
                ui.icon('bar_chart', color='indigo-7')
            with ui.column().classes('gap-1'):
                ui.label('Acompanhe indicadores e análises completas do processo.').classes('text-[13px]')
                ui.label('Abrir relatórios →').classes('link')
    with ui.element('div').classes('w-full grid gap-4 grid-cols-1 xl:grid-cols-[minmax(0,1fr)_320px]'):
        with ui.column().classes('min-w-0 gap-4'):
            corpo()
        with ui.column().classes('gap-0'):
            lateral()
def entrar_teams(e):
    if e['teams'].startswith('https://teams.microsoft.com/'):
        ui.navigate.to(e['teams'], new_tab=True)
    else:
        ui.notify('Link do Teams não cadastrado. Edite a entrevista em Entrevistas.', type='warning')
def fluxo(v):
    pend = next((i for i, a in enumerate(v['aprovacoes']) if not a['ok']), None)
    for i, a in enumerate(v['aprovacoes']):
        atual = i == pend and v['etapa'] == E_PROPOSTA
        estilo = 'background:#4f46e5;color:#fff' if a['ok'] else 'background:#c26c00;color:#fff' if atual else 'background:#eef0f7;color:#1f1d3a'
        with ui.row().classes('no-wrap mt-3 items-start'):
            ui.label('✓' if a['ok'] else str(i + 1)).classes('num').style(estilo + ';width:30px;height:30px')
            with ui.column().classes('gap-0'):
                ui.label(a['papel']).classes('font-semibold text-[14px]')
                ui.label(a['pessoa']).classes('muted text-[13px]')
                st = f"Aprovado no Approvals em {fmt(a['data'])}" if a['ok'] else 'Aguardando no Approvals' if atual else 'Pendente'
                ui.label(st).classes('text-[12px]').style('color:#c26c00' if atual else 'color:#6b6a85')
def confirmar_aprov(holder, v, depois):
    if negar('vaga.aprovar', v):
        return
    if not ativa(v):
        ui.notify('Vaga em espera ou cancelada: reative antes de registrar aprovações.', type='warning')
        return
    pend = next((a for a in v['aprovacoes'] if not a['ok']), None)
    if not pend:
        return
    papel_ini = pend['papel']
    def go():
        atual = next((a for a in v['aprovacoes'] if not a['ok']), None) if v in VAGAS else None
        if v not in VAGAS or v['etapa'] != E_PROPOSTA or not ativa(v) or not atual or atual['papel'] != papel_ini:
            _avisar('O controle desta vaga mudou enquanto a confirmação estava aberta. Nada foi registrado.', 'warning')
            depois()
            return
        papel = registrar_aprovacao(v)
        if papel:
            fim = '' if aprov_pendentes(v) else ' Todas registradas: mova o candidato para “Contratado” e conclua a vaga.'
            ui.notify(f'Aprovação de {papel} registrada.{fim}', type='positive', multi_line=True)
        depois()
    dlg_confirmar(holder, 'Registrar aprovação',
                  f"Confirmar que “{pend['papel']}” ({pend['pessoa']}) já aprovou a contratação para "
                  f"{v['titulo']} no Approvals?\nEste registro é apenas um controle interno do RH.", 'Registrar', go)
# =====================================================================
# PÁGINA — Candidatos
# =====================================================================
@ui.page('/candidatos')
def pg_candidatos(col: int | None = None, status: str = 'Ativos', modo: str = 'candidaturas'):
    if (r := guarda(None)) is not None:
        return r
    holder = layout('candidatos')
    registrar_acesso('consulta', 'Lista de candidatos')
    filtros_st = {'Ativos': lambda c: cand_ativo(c), 'Encerrados': lambda c: not cand_ativo(c),
                  'Reprovados': lambda c: c.get('status') == ST_REPROVADO,
                  'Desistentes': lambda c: c.get('status') == ST_DESISTENTE, 'Todos': lambda c: True}
    st = dict(modo=modo if modo in ('candidaturas', 'pessoas') else 'candidaturas',
              busca='', vaga='Todas', col=col if col in range(5) else 'Todas',
              status=status if status in filtros_st else 'Ativos')
    def atualizar(_=None):
        corpo.refresh()
    titulo_secao('Candidatos', 'Candidaturas por vaga e banco de talentos (um cadastro único por pessoa).',
                 ('Novo candidato', lambda: dlg_candidato(holder, atualizar)) if pode('cand.gerenciar') else None)
    with ui.row().classes('w-full items-center gap-2 mt-3'):
        ui.input(placeholder='Buscar por nome, vaga ou competência', on_change=lambda e: (st.update(busca=e.value or ''), corpo.refresh())
                 ).props('outlined dense clearable debounce=300').classes('w-72 bg-white')
        opcoes_vaga = {'Todas': 'Todas'}
        opcoes_vaga.update({v['id']: f"{v['titulo']} • {codigo(v)}" for v in sorted(VG(), key=lambda v: v['titulo'])
                            if any(c['vaga_id'] == v['id'] for c in CS())})
        ui.select(opcoes_vaga, value='Todas', label='Vaga',
                  on_change=lambda e: (st.update(vaga=e.value), corpo.refresh())).props('outlined dense').classes('w-60 bg-white')
        sel_col = ui.select({'Todas': 'Todas', **{i: c[0] for i, c in enumerate(COLUNAS)}}, value=st['col'], label='Etapa da candidatura',
                            on_change=lambda e: (st.update(col=e.value), corpo.refresh())).props('outlined dense').classes('w-48 bg-white')
        ui.select(list(filtros_st), value=st['status'], label='Status',
                  on_change=lambda e: (st.update(status=e.value), corpo.refresh())).props('outlined dense').classes('w-36 bg-white')
    @ui.refreshable
    def corpo():
        termo = st['busca'].lower()
        with ui.row().classes('gap-2 mt-3'):
            for k, rot in (('candidaturas', 'Candidaturas'), ('pessoas', f'Banco de talentos ({len(PS())} pessoas)')):
                ui.button(rot, on_click=lambda k=k: (st.update(modo=k), corpo.refresh())).props(
                    'no-caps rounded ' + ('unelevated color=indigo-7' if st['modo'] == k else 'outline color=indigo-7'))
        if st['modo'] == 'pessoas':
            ui.label('No banco de talentos valem só a busca por nome, e-mail ou competência.').classes('muted text-xs')
            tabela_pessoas(termo)
            return
        lista = [c for c in CS()
                 if filtros_st[st['status']](c)
                 and (not termo or termo in f"{c['nome']} {vaga(c['vaga_id'])['titulo']} {' '.join(c['tags'])}".lower())
                 and (st['vaga'] == 'Todas' or c['vaga_id'] == st['vaga'])
                 and (st['col'] == 'Todas' or c['col'] == st['col'])]
        lista.sort(key=lambda c: c['data'], reverse=True)
        base = [c for c in CS() if filtros_st[st['status']](c)]
        with grade(None, 160).classes('mt-3'):
            for i, (nome, cor) in enumerate(COLUNAS):
                with ui.element('div').classes('card kpi p-3' + (' kpi-on' if st['col'] == i else '')).style(f'background:{cor}').on(
                        'click', lambda i=i: sel_col.set_value('Todas' if st['col'] == i else i)):
                    ui.label(nome).classes('text-[13px]')
                    ui.label(str(sum(c['col'] == i for c in base))).classes('text-[26px] font-bold')
        with ui.element('div').classes('card p-4 w-full mt-3'):
            g = tabela(['Candidato', 'Vaga', 'Etapa', 'Competências', 'Atualizado em', ''], '1.6fr 1.8fr 1.3fr 1.8fr 1fr 44px')
            with g:
                for c in lista:
                    v = vaga(c['vaga_id'])
                    with ui.element('div').classes('contents row-hover'):
                        with ui.element('div').classes('td gap-2'):
                            avatar(c['nome'])
                            with ui.column().classes('gap-0'):
                                ui.label(c['nome']).classes('link text-[14px]').on('click', lambda c=c: abrir_ficha(c))
                                ui.label(email_cand(c)).classes('muted text-xs')
                        if v['etapa'] in RECRUTAMENTO and not cancelada(v):
                            ui.label(f"{v['titulo']} • {v['area']}").classes('td link').on('click', lambda v=v: ui.navigate.to(f"/ats?vaga_id={v['id']}"))
                        else:
                            ui.label(f"{v['titulo']} • {v['area']}").classes('td')
                        with ui.element('div').classes('td gap-1 flex-wrap'):
                            ui.label(COLUNAS[c['col']][0])
                            status_pill_cand(c)
                        with ui.element('div').classes('td flex-wrap'):
                            for t in c['tags']:
                                ui.label(t).classes('tag')
                        ui.label(fmt(c['data'])).classes('td')
                        with ui.element('div').classes('td'):
                            with ui.button(icon='more_horiz').props('flat dense round'):
                                menu_candidato(holder, c, atualizar)
            if not lista:
                vazio('Nenhum candidato encontrado.')
            ui.label(f'{len(lista)} candidato(s)').classes('muted text-[13px] mt-2')
    corpo()
# =====================================================================
# PÁGINA — Entrevistas
# =====================================================================
# =====================================================================
# PÁGINA — Ficha do candidato (cadastro único) e banco de talentos
# =====================================================================
def tabela_pessoas(termo):
    lista = [p for p in PS() if not termo or termo in f"{p['nome']} {p['email']} {' '.join(p['tags'])}".lower()]
    with ui.element('div').classes('card p-4 w-full mt-3'):
        g = tabela(['Candidato', 'Candidaturas', 'Última candidatura', 'Competências', 'Cadastrado em'],
                   '1.8fr .9fr 1.9fr 1.7fr 1fr')
        with g:
            for p in lista:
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
                    ui.label(f'{ativas} em processo / {len(cs)}').classes('td')
                    with ui.element('div').classes('td gap-1 flex-wrap'):
                        if ult and vo:
                            ui.label(f"{vo['titulo']} • {COLUNAS[ult['col']][0]}")
                            status_pill_cand(ult)
                        else:
                            ui.label('— sem candidatura —').classes('muted')
                    with ui.element('div').classes('td flex-wrap'):
                        for t in p['tags']:
                            ui.label(t).classes('tag')
                    ui.label(fmt(p['criado_em'])).classes('td')
        if not lista:
            vazio('Nenhuma pessoa encontrada.')
        ui.label(f'{len(lista)} pessoa(s) no cadastro').classes('muted text-[13px] mt-2')
def dlg_pessoa(holder, p, depois):
    """Edita os dados da pessoa (valem para todas as candidaturas dela)."""
    if negar('cand.gerenciar'):
        return
    versao_ini = p.get('versao')
    d, card = novo_dialogo(holder, f"Editar dados — {p['nome']}", 580)
    with card:
        nome = ui.input('Nome completo *', value=p['nome']).classes('w-full').props('outlined maxlength=120')
        with ui.row().classes('w-full no-wrap'):
            email = ui.input('E-mail', value=p['email']).classes('flex-1').props('outlined maxlength=160')
            tel = ui.input('Telefone', value=p['telefone']).classes('w-44').props('outlined maxlength=40')
        linkedin = ui.input('LinkedIn', value=p['linkedin']).classes('w-full').props('outlined maxlength=255')
        tags = ui.input('Competências (separe por vírgula)', value=', '.join(p['tags'])).classes('w-full').props('outlined')
        resumo = ui.textarea('Resumo do perfil', value=p['resumo']).classes('w-full').props('outlined autogrow maxlength=4000')
        ui.label('Nome, e-mail e competências também são atualizados em todas as candidaturas desta pessoa.').classes('muted text-xs')
    def salvar():
        n = (nome.value or '').strip()
        m = (email.value or '').strip().lower()
        if len(n) < 3:
            ui.notify('Informe o nome completo.', type='warning')
            return
        if m and not EMAIL_OK.match(m):
            ui.notify('Informe um e-mail válido (ou deixe em branco).', type='warning')
            return
        outra = pessoa_por_email(m)
        if outra and outra['id'] != p['id']:
            ui.notify(f"Já existe outro cadastro com este e-mail: {outra['nome']}.", type='warning')
            return
        if desatualizado(p, PESSOAS, versao_ini):
            d.close()
            depois()
            return
        novo = dict(p, nome=n, email=m, telefone=(tel.value or '').strip(), linkedin=(linkedin.value or '').strip(),
                    tags=[t.strip() for t in (tags.value or '').split(',') if t.strip()], resumo=(resumo.value or '').strip())
        try:
            db.salvar_pessoa(novo)
        except db.Conflito:
            recarregar_pessoa(p)
            _avisar(MSG_CONFLITO, 'warning')
            d.close()
            depois()
            return
        except Exception as erro:  # noqa: BLE001
            _avisar(f'Erro ao salvar no MySQL — a alteração NÃO foi gravada: {db.mensagem_erro(erro)}')
            return
        p.update(novo)
        sincronizar_candidaturas(p)
        PESSOAS.sort(key=lambda x: x['nome'].lower())
        log(f'Cadastro do candidato atualizado: {n}')
        d.close()
        ui.notify('Dados salvos.', type='positive')
        depois()
    botoes(d, card, 'Salvar', salvar)
    d.open()
def excluir_pessoa_ui(holder, p):
    if negar('cand.gerenciar'):
        return
    if candidaturas_de(p['id']):
        ui.notify('Esta pessoa ainda tem candidaturas. Exclua as candidaturas antes de excluir o cadastro.', type='warning')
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
        for a in [a for a in ANEXOS if a['pessoa_id'] == p['id']]:  # o MySQL já apagou os registros
            apagar_arquivo(a)
            ANEXOS.remove(a)
        log(f"Cadastro de candidato excluído: {p['nome']}")
        ui.navigate.to('/candidatos?modo=pessoas')
    dlg_confirmar(holder, 'Excluir cadastro', f"Excluir o cadastro de {p['nome']}? As observações também serão apagadas.",
                  'Excluir', go)
def adicionar_obs(p, texto, cand_id):
    if negar('cand.gerenciar'):
        return False
    t = (texto or '').strip()
    if len(t) < 2:
        ui.notify('Escreva a observação.', type='warning')
        return False
    u = sessao()
    o = dict(id=None, pessoa_id=p['id'], cand_id=cand_id, quando=datetime.now().replace(microsecond=0),
             autor=u['nome'] if u else '', texto=t[:2000])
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
    dlg_confirmar(holder, 'Excluir observação', 'Excluir esta observação?', 'Excluir', go)
# ---------- currículos e anexos (v0.16)
TIPOS_ANEXO = ['Currículo', 'Carta de apresentação', 'Certificado', 'Portfólio', 'Outro']
EXT_ANEXO = {'.pdf', '.doc', '.docx', '.odt', '.rtf', '.txt', '.jpg', '.jpeg', '.png'}
MAX_ANEXO_MB = 10
def pasta_anexos():
    """Pasta onde os arquivos ficam no servidor. Pode ser trocada pela variável RH_ANEXOS."""
    p = Path(os.environ.get('RH_ANEXOS') or Path(__file__).with_name('anexos'))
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
        ui.notify('Seu perfil não pode ver os documentos deste candidato.', type='warning')
        return
    try:
        dados = caminho_anexo(a).read_bytes()
    except OSError:
        ui.notify('Arquivo não encontrado no servidor. Ele pode ter sido movido ou apagado da pasta anexos.', type='negative')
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
        apagar_arquivo(a)
        if a in ANEXOS:
            ANEXOS.remove(a)
        p = pessoa(a['pessoa_id'])
        log(f"Anexo excluído: {a['nome']}" + (f" ({p['nome']})" if p else ''))
        depois()
    dlg_confirmar(holder, 'Excluir anexo', f"Excluir “{a['nome']}”? O arquivo será apagado do servidor.", 'Excluir', go)
def card_anexos(holder, p, gerencia, dados_ok, depois, st=None):
    anexos = [a for a in ANEXOS if a['pessoa_id'] == p['id']]
    with ui.element('div').classes('card p-4 w-full'):
        ui.label(f'Currículo e anexos ({len(anexos)})').classes('font-bold')
        if not dados_ok:
            ui.label('Os documentos deste candidato estão ocultos para o seu perfil.').classes('muted text-[13px] mt-1')
            return
        if gerencia:
            tipo = ui.select(TIPOS_ANEXO, value=TIPOS_ANEXO[0], label='Tipo do documento').classes('w-full mt-2').props('outlined dense')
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
                    ui.notify('Tipo de arquivo não permitido. Use PDF, Word, TXT ou imagem.', type='warning')
                    return
                if len(dados) > MAX_ANEXO_MB * 1024 * 1024:
                    ui.notify(f'Arquivo maior que {MAX_ANEXO_MB} MB.', type='warning')
                    return
                u = sessao()
                a = dict(id=None, pessoa_id=p['id'], tipo=tipo.value, nome=nome,
                         arquivo=f"{p['id']}_{secrets.token_hex(8)}{ext}", tamanho=len(dados),
                         quando=datetime.now().replace(microsecond=0), autor=u['nome'] if u else '')
                try:
                    caminho_anexo(a).write_bytes(dados)
                except OSError as erro:
                    ui.notify(f'Não foi possível salvar o arquivo no servidor: {erro}', type='negative')
                    return
                if _tentar(db.inserir_anexo, a) is None:
                    apagar_arquivo(a)  # sem registro no banco, não deixa arquivo solto
                    return
                ANEXOS.insert(0, a)
                log(f"Anexo enviado: {nome} ({a['tipo']}) — {p['nome']}")
                ui.notify(f'{nome} anexado.', type='positive')
                depois()
            ui.upload(label=f'Enviar arquivo (até {MAX_ANEXO_MB} MB)', on_upload=ao_enviar, auto_upload=True,
                      max_file_size=MAX_ANEXO_MB * 1024 * 1024).props(
                f"flat bordered color=indigo-7 accept=\"{','.join(sorted(EXT_ANEXO))}\"").classes('w-full mt-2')
            ui.label('PDF, Word, TXT ou imagem. Os arquivos ficam no servidor do portal, visíveis só para perfis com acesso '
                     'aos dados do candidato.').classes('muted text-xs')
        if st is not None and any(a['nome'].lower().endswith('.pdf') for a in anexos):
            ui.switch('Exibir o PDF mais recente automaticamente', value=pdf_auto(),
                      on_change=lambda e: (definir_pdf_auto(e.value), st.update(ver=None), depois())
                      ).props('dense color=indigo-7').classes('mt-2 text-[13px]')
        if not anexos:
            ui.label('Nenhum documento anexado.').classes('muted text-[13px] mt-2')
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
                        'flat dense round size=sm color=indigo-7').tooltip('Exibir no visualizador')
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
                ui.label('Visualizar documento').classes('font-bold')
                if a:
                    ui.label(f"{a['nome']} • {a['tipo']} • enviado em {a['quando'].strftime('%d/%m/%Y')}"
                             + ('' if escolhido else ' • mais recente')).classes('muted text-[12px]').style('overflow-wrap:anywhere')
            if a:
                url = link_pdf(a) if caminho_anexo(a).exists() else None
                if url:
                    ui.button('Abrir em nova aba', icon='open_in_new', on_click=lambda u=url: ui.navigate.to(u, new_tab=True)).props(
                        'flat dense no-caps color=indigo-7')
                ui.button(icon='download', on_click=lambda: baixar_anexo(a, p)).props('flat dense round color=indigo-7')
        if not pdfs:
            ui.label('Nenhum PDF anexado. Envie o currículo em PDF no cartão “Currículo e anexos” para visualizá-lo aqui.').classes('muted text-[13px] mt-2')
            return
        if not a:
            ui.label('Exibição automática desligada. Clique no ícone de olho de um PDF em “Currículo e anexos”.').classes('muted text-[13px] mt-2')
            return
        if not url:
            ui.label('Arquivo não encontrado no servidor (pasta anexos).').classes('text-[13px] mt-2').style('color:#b42318')
            return
        ui.element('iframe').props(f'src="{url}" title="Visualizador de PDF"').classes('w-full mt-2').style(
            'height:80vh;border:1px solid #e6e8f0;border-radius:8px;background:#f7f7fb')
@ui.page('/candidato/{pid}')
def pg_candidato(pid: int):
    if (r := guarda(None)) is not None:
        return r
    holder = layout('candidatos', 'Recrutamento & Seleção | Ficha do candidato')
    st = dict(ver=None)  # anexo escolhido para o visualizador (None = automático)
    def atualizar(_=None):
        corpo.refresh()
    @ui.refreshable
    def corpo():
        ui.label('← Voltar para Candidatos').classes('link').on('click', lambda: ui.navigate.to('/candidatos?modo=pessoas'))
        p = pessoa(pid)
        if not p or not pessoa_visivel(p):
            with ui.element('div').classes('card w-full'):
                vazio('Candidato não encontrado ou fora do seu acesso.')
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
                            for t in p['tags']:
                                ui.label(t).classes('tag')
                    ui.label(f"Cadastrado em {fmt(p['criado_em'])} • {len(cs)} candidatura(s)").classes('muted text-xs mt-1')
                if gerencia:
                    ui.button('Incluir em vaga', icon='person_add',
                              on_click=lambda: dlg_selecionar_cand(holder, atualizar, None, p['id'])).props('no-caps unelevated color=indigo-7')
                    ui.button('Editar dados', icon='edit', on_click=lambda: dlg_pessoa(holder, p, atualizar)).props('no-caps outline color=indigo-7')
                    with ui.button(icon='more_horiz').props('flat dense round'):
                        with ui.menu():
                            ui.menu_item('Excluir cadastro', lambda: excluir_pessoa_ui(holder, p))
            if p['resumo']:
                ui.label(p['resumo']).classes('text-[13px] mt-3 p-3 rounded whitespace-pre-line').style('background:#f7f7fb')
        with ui.element('div').classes('w-full grid gap-4 grid-cols-1 xl:grid-cols-[minmax(0,1fr)_380px]'):
            with ui.column().classes('min-w-0 gap-4'):
                # ---------- candidaturas
                with ui.element('div').classes('card p-4 w-full'):
                    ui.label(f'Candidaturas ({len(cs)})').classes('font-bold')
                    if not cs:
                        ui.label('Nenhuma candidatura. Use “Incluir em vaga” para colocar esta pessoa em um processo.').classes('muted text-[13px] mt-1')
                    for c in cs:
                        v = vaga(c['vaga_id'])
                        with ui.row().classes('w-full items-center no-wrap gap-3 py-2').style('border-bottom:1px solid #f0f1f6'):
                            ui.icon(ICONES.get(v['area'], 'work_outline')).classes('text-[#45435e]')
                            with ui.column().classes('gap-0 flex-1 min-w-0'):
                                lbl = ui.label(f"{v['titulo']} • {v['area']}").classes('font-semibold text-[14px]')
                                if v['etapa'] in RECRUTAMENTO and not cancelada(v):
                                    lbl.classes('link').on('click', lambda v=v: ui.navigate.to(f"/ats?vaga_id={v['id']}"))
                                ui.label(f"{codigo(v)} • Vaga em: {ETAPAS[v['etapa'] - 1]} • Atualizado em {fmt(c['data'])}").classes('muted text-[11px]')
                                if c.get('motivo_saida'):
                                    ui.label(f"Motivo: {c['motivo_saida']}").classes('muted text-[11px]')
                            ui.label(COLUNAS[c['col']][0]).classes('pill').style(f"background:{COLUNAS[c['col']][1]};color:#1f1d3a")
                            status_pill_cand(c)
                            sit_pill(v)
                            with ui.button(icon='more_horiz').props('flat dense round'):
                                menu_candidato(holder, c, atualizar, ficha=True)
                # ---------- entrevistas
                with ui.element('div').classes('card p-4 w-full'):
                    ui.label(f'Entrevistas ({len(ents)})').classes('font-bold')
                    if not ents:
                        ui.label('Nenhuma entrevista registrada.').classes('muted text-[13px] mt-1')
                    for e in ents:
                        c = cand(e['cand_id'])
                        v = vaga(c['vaga_id']) if c else None
                        with ui.row().classes('w-full items-center no-wrap gap-3 py-2' + (' opacity-60' if e['data'] < h else '')).style(
                                'border-bottom:1px solid #f0f1f6'):
                            with ui.column().classes('items-center gap-0 rounded-md px-2 py-1').style('background:#eef0f7'):
                                ui.label(DIAS[e['data'].weekday()]).classes('muted text-[11px]')
                                ui.label(str(e['data'].day)).classes('text-[18px] font-bold leading-tight')
                                ui.label(MESES[e['data'].month - 1]).classes('muted text-[11px]')
                            with ui.column().classes('gap-0 flex-1 min-w-0'):
                                ui.label(f"{e['tipo']} • {e['inicio']} – {e['fim']}").classes('font-semibold text-[13px]')
                                ui.label(f"{v['titulo'] if v else '—'} • {fmt(e['data'])}").classes('muted text-[11px]')
                                if e.get('entrevistadores'):
                                    ui.label('Entrevistadores: ' + ', '.join(nomes_entrevistadores(e))).classes('muted text-[11px]')
                                resumo_pareceres(e)
                            if not ja_ocorreu(e):
                                ui.button('Entrar no Teams', on_click=lambda e=e: entrar_teams(e)).props('no-caps outline dense color=indigo-7')
                            elif pode_parecer(e):
                                ui.button('Parecer', icon='rate_review', on_click=lambda e=e: dlg_parecer(holder, e, atualizar)).props(
                                    'no-caps outline dense color=indigo-7')
                # ---------- histórico
                ids_v = {c['vaga_id'] for c in cs}
                hist = [x for x in HISTORICO if (x['vaga_id'] in ids_v or x['vaga_id'] is None) and p['nome'] in x['txt']][:30]
                with ui.element('div').classes('card p-4 w-full'):
                    ui.label('Histórico').classes('font-bold')
                    if not hist:
                        ui.label('Nenhum registro.').classes('muted text-[13px] mt-1')
                    for x in hist:
                        ui.label(f"{x['quando'].strftime('%d/%m/%Y %H:%M')} — {x['txt']}").classes('text-[13px] mt-1')
                visualizador_pdf(p, dados_ok, st)
            # ---------- observações
            with ui.column().classes('gap-4 w-full'):
                card_anexos(holder, p, gerencia, dados_ok, atualizar, st)
                with ui.element('div').classes('card p-4 w-full'):
                    ui.label(f'Observações da equipe ({len(obs)})').classes('font-bold')
                    if gerencia:
                        txt = ui.textarea(placeholder='Escreva uma observação para a equipe...').classes('w-full mt-2').props(
                            'outlined autogrow maxlength=2000')
                        ref = ui.select({None: 'Geral (sobre a pessoa)', **{c['id']: vaga(c['vaga_id'])['titulo'] for c in cs}},
                                        value=None, label='Referente a').classes('w-full').props('outlined dense')
                        def add():
                            if adicionar_obs(p, txt.value, ref.value):
                                ui.notify('Observação registrada.', type='positive')
                                atualizar()
                        ui.button('Adicionar observação', icon='add_comment', on_click=add).props(
                            'no-caps unelevated color=indigo-7').classes('w-full')
                    if not obs:
                        ui.label('Nenhuma observação.').classes('muted text-[13px] mt-2')
                    for o in obs:
                        with ui.column().classes('w-full gap-0 p-2 rounded mt-2').style('background:#f7f7fb'):
                            with ui.row().classes('w-full items-center no-wrap'):
                                ui.label(f"{o['autor'] or '—'} • {o['quando'].strftime('%d/%m/%Y %H:%M')}").classes('muted text-[11px] flex-1')
                                if (u and o['autor'] == u['nome']) or pode('admin.cadastros'):
                                    ui.button(icon='delete_outline', on_click=lambda o=o: excluir_obs_ui(holder, o, atualizar)).props(
                                        'flat dense round size=sm color=grey-7')
                            cv = cand(o['cand_id']) if o.get('cand_id') else None
                            if cv and vaga(cv['vaga_id']):
                                ui.label(f"Sobre: {vaga(cv['vaga_id'])['titulo']}").classes('text-[11px]').style('color:#2f6fde')
                            ui.label(o['texto']).classes('text-[13px] whitespace-pre-line')
    with ui.column().classes('w-full gap-4'):
        corpo()
@ui.page('/entrevistas')
def pg_entrevistas(filtro: str = 'proximas'):
    if (r := guarda(None)) is not None:
        return r
    holder = layout('entrevistas')
    st = dict(filtro=filtro if filtro in ('hoje', 'semana', 'proximas', 'semlink', 'minhas', 'parecer', 'todas') else 'proximas')
    def atualizar(_=None):
        corpo.refresh()
    def editar_link(e):
        if negar('entrevista.gerenciar', vaga(cand(e['cand_id'])['vaga_id'])):
            return
        versao_ini = e.get('versao')
        d, card = novo_dialogo(holder, 'Link da reunião do Teams', 520)
        with card:
            inp = ui.input('Link', value=e['teams'], placeholder='https://teams.microsoft.com/...').classes('w-full').props('outlined')
        def salvar():
            lk = (inp.value or '').strip()
            if lk and not lk.startswith('https://teams.microsoft.com/'):
                ui.notify('O link deve começar com https://teams.microsoft.com/', type='warning')
                return
            if desatualizado(e, ENTREVISTAS, versao_ini):
                d.close()
                atualizar()
                return
            e['teams'] = lk
            if not gravar('ent', e):
                d.close()
                atualizar()
                return
            c = cand(e['cand_id'])
            log(f"Link do Teams atualizado: {c['nome']} ({fmt(e['data'])})", c['vaga_id'])
            d.close()
            ui.notify('Link atualizado.', type='positive')
            atualizar()
        botoes(d, card, 'Salvar', salvar)
        d.open()
    def cancelar(e):
        c = cand(e['cand_id'])
        if negar('entrevista.gerenciar', vaga(c['vaga_id'])):
            return
        def go():
            if e not in ENTREVISTAS:
                return
            if not excluir('ent', e):
                atualizar()
                return
            enfileirar_cancelamento(e)
            ENTREVISTAS.remove(e)
            log(f"Entrevista cancelada: {c['nome']} ({fmt(e['data'])})", c['vaga_id'])
            atualizar()
        dlg_confirmar(holder, 'Cancelar entrevista', f"Cancelar a entrevista de {c['nome']} em {fmt(e['data'])} às {e['inicio']}?",
                      'Cancelar entrevista', go)
    @ui.refreshable
    def corpo():
        titulo_secao('Entrevistas', 'Agenda de entrevistas dos processos seletivos.',
                     ('Agendar entrevista', lambda: dlg_entrevista(holder, atualizar)) if pode('entrevista.gerenciar') else None)
        h = hoje()
        grupos = {
            'hoje': [e for e in ES() if e['data'] == h],
            'semana': entrevistas_semana(),
            'proximas': entrevistas_futuras(),
            'semlink': [e for e in entrevistas_futuras() if not e['teams']],
            'todas': list(ES()),
            'minhas': [e for e in entrevistas_futuras() if sessao() and sessao()['id'] in (e.get('entrevistadores') or [])],
            'parecer': sorted((e for e in ES() if ja_ocorreu(e) and not pareceres_de(e)
                               and cand(e['cand_id']) and cand_ativo(cand(e['cand_id']))), key=lambda e: (e['data'], e['inicio'])),
        }
        with ui.row().classes('w-full items-center gap-2'):
            ui.button('Nova reunião no Teams', icon='video_call',
                      on_click=lambda: ui.navigate.to('https://teams.microsoft.com/l/meeting/new', new_tab=True)).props('outline no-caps dense color=indigo-7')
            if PARAM.get('bookings_pagina'):
                ui.button('Página do Bookings', icon='event_available',
                          on_click=lambda: ui.navigate.to(PARAM['bookings_pagina'], new_tab=True)).props('outline no-caps dense color=indigo-7')
            ui.button('Calendário da semana', icon='view_week',
                      on_click=lambda: ui.navigate.to('/entrevistas/semana')).props('outline no-caps dense color=indigo-7')
            ui.button('Exportar para o calendário (.ics)', icon='calendar_month',
                      on_click=lambda: baixar_ics(grupos[st['filtro']])).props('outline no-caps dense color=indigo-7')
            ui.label('Agenda: ' + (MODOS_AGENDA.get(PARAM.get('agenda_modo') or 'manual', 'Manual')
                                  + ('' if integracao_ativa() or (PARAM.get('agenda_modo') or 'manual') == 'manual' else ' (inativa: falta o segredo)'))
                     ).classes('muted text-xs')
            ui.space()
            if pode('admin.cadastros'):
                ui.button('Integração Teams / Bookings', icon='settings',
                          on_click=lambda: dlg_integracao(holder, atualizar)).props('flat no-caps dense color=indigo-7')
        filtrar = lambda f: (st.update(filtro=f), corpo.refresh())
        with grade(None, 200):
            kpi('today', COR_RECR, '#fff', 'Hoje', len(grupos['hoje']), 'Filtrar', lambda: filtrar('hoje'), st['filtro'] == 'hoje')
            kpi('date_range', COR_RECR, '#fff', 'Nesta semana', len(grupos['semana']), 'Filtrar', lambda: filtrar('semana'), st['filtro'] == 'semana')
            kpi('event_available', COR_CONC, '#fff', 'Próximas', len(grupos['proximas']), 'Filtrar', lambda: filtrar('proximas'), st['filtro'] == 'proximas')
            kpi('link_off', COR_APROV, '#fff', 'Sem link do Teams', len(grupos['semlink']), 'Completar links',
                lambda: filtrar('semlink'), st['filtro'] == 'semlink')
            kpi('person', COR_RECR, '#fff', 'Minhas entrevistas', len(grupos['minhas']), 'Filtrar',
                lambda: filtrar('minhas'), st['filtro'] == 'minhas')
            kpi('rate_review', COR_APROV, '#fff', 'Pareceres pendentes', len(grupos['parecer']), 'Registrar',
                lambda: filtrar('parecer'), st['filtro'] == 'parecer')
        rotulos = {'hoje': 'de hoje', 'semana': 'desta semana', 'proximas': 'próximas', 'semlink': 'sem link do Teams',
                   'minhas': 'em que você é entrevistador', 'parecer': 'que já aconteceram e ainda não têm parecer',
                   'todas': 'todas, incluindo passadas'}
        with ui.row().classes('items-center gap-2'):
            ui.label(f"Exibindo entrevistas {rotulos[st['filtro']]}").classes('muted text-[13px]')
            if st['filtro'] != 'todas':
                ui.button('Ver todas (incluindo passadas)', on_click=lambda: filtrar('todas')).props('flat dense no-caps color=indigo-7')
        lista = sorted(grupos[st['filtro']], key=lambda e: (e['data'], e['inicio']))
        if not lista:
            with ui.element('div').classes('card w-full'):
                vazio('Nenhuma entrevista neste filtro.')
            return
        dias = sorted({e['data'] for e in lista})
        for dia in dias:
            rot = 'Hoje' if dia == h else 'Amanhã' if dia == h + timedelta(days=1) else ''
            ui.label(f"{DIAS[dia.weekday()]} • {fmt(dia)}" + (f'  ({rot})' if rot else '')).classes(
                'font-bold mt-2' + (' muted' if dia < h else ''))
            for e in [x for x in lista if x['data'] == dia]:
                c = cand(e['cand_id'])
                v = vaga(c['vaga_id'])
                with ui.row().classes('card p-3 w-full items-center no-wrap gap-3' + (' opacity-60' if dia < h else '')):
                    ui.label(f"{e['inicio']}\n{e['fim']}").classes('font-semibold text-center whitespace-pre text-[13px] w-14')
                    avatar(c['nome'])
                    with ui.column().classes('gap-0 flex-1 min-w-0'):
                        with ui.row().classes('items-center gap-2'):
                            ui.label(c['nome']).classes('font-semibold')
                            status_pill_cand(c)
                        ui.label(f"{v['titulo']} • {v['area']}  |  {e['tipo']}").classes('muted text-[13px]')
                        ui.label(' • '.join(x for x in [
                            'Entrevistadores: ' + (', '.join(nomes_entrevistadores(e)) or 'a definir'),
                            MODALIDADES.get(e.get('modalidade') or 'teams', '') + (f": {e['local']}" if e.get('local') else ''),
                            (f"{len(pareceres_de(e))} parecer(es)" if pareceres_de(e) else ('Parecer pendente' if ja_ocorreu(e) else '')),
                            ('Sincronizando com ' + PARAM['agenda_modo'].title() if integracao_ativa() and not e['teams']
                             and (e.get('modalidade') or 'teams') == 'teams' else '')] if x)).classes('muted text-[12px]')
                    if e['teams']:
                        ui.badge('Link ok', color='green-1', text_color='green-9')
                    else:
                        ui.badge('Sem link', color='orange-1', text_color='orange-9')
                    ui.button('Entrar no Teams', on_click=lambda e=e: entrar_teams(e)).props('no-caps outline dense color=indigo-7')
                    with ui.button(icon='more_vert').props('flat dense round'):
                        with ui.menu():
                            if cand_ativo(c):
                                ui.menu_item('Reagendar', lambda e=e: dlg_entrevista(holder, atualizar, ent=e))
                            if pode_parecer(e):
                                ui.menu_item('Registrar parecer', lambda e=e: dlg_parecer(holder, e, atualizar))
                            ui.menu_item('Adicionar ao meu calendário (.ics)', lambda e=e: baixar_ics([e], f"entrevista_{e['id']}.ics"))
                            ui.menu_item('Editar link do Teams', lambda e=e: editar_link(e))
                            ui.menu_item('Cancelar entrevista', lambda e=e: cancelar(e))
    with ui.column().classes('w-full gap-3'):
        corpo()
# =====================================================================
# PÁGINA — Aprovações da contratação (controle; oficial no Approvals)
# =====================================================================
@ui.page('/aprovacoes')
def pg_aprovacoes():
    if (r := guarda(None)) is not None:
        return r
    holder = layout('aprovacoes')
    abertos = set()  # vagas expandidas
    def alternar(vid):
        abertos.symmetric_difference_update({vid})
        corpo.refresh()
    def acoes_aprov(v, ok, total):
        ui.button('Painel da vaga', on_click=lambda v=v: ui.navigate.to(f"/ats?vaga_id={v['id']}")).props('flat no-caps dense color=indigo-7')
        if not pode('vaga.aprovar', v):
            return
        if not ativa(v):
            if pode('vaga.etapa', v):
                ui.button('Reativar vaga', icon='play_arrow',
                          on_click=lambda v=v: dlg_situacao(holder, v, SIT_ATIVA, atualizar)).props('outline no-caps dense color=indigo-7')
            return
        ui.button('Reiniciar', on_click=lambda v=v: reiniciar(v)).props('outline no-caps dense color=indigo-7')
        if ok < total:
            ui.button('Registrar aprovação', icon='check',
                      on_click=lambda v=v: confirmar_aprov(holder, v, atualizar)).props('unelevated no-caps dense color=indigo-7')
        else:
            ui.button('Concluir vaga', icon='skip_next',
                      on_click=lambda v=v: tentar_avancar(holder, v, atualizar)).props('unelevated no-caps dense color=green-8')
    def atualizar(_=None):
        corpo.refresh()
    def reiniciar(v):
        if negar('vaga.aprovar', v):
            return
        def go():
            if v not in VAGAS or v['etapa'] != E_PROPOSTA:
                _avisar('Esta vaga não está mais em Proposta. Nada foi alterado.', 'warning')
                atualizar()
                return
            if reiniciar_aprovacoes(v):
                ui.notify(f"Controle de {v['titulo']} reiniciado.")
            atualizar()
        dlg_confirmar(holder, 'Reiniciar controle', f"Reiniciar o controle de aprovações de {v['titulo']}? "
                      'Use quando a proposta for refeita e o fluxo recomeçar no Approvals.', 'Reiniciar', go)
    @ui.refreshable
    def corpo():
        titulo_secao('Aprovações da contratação', '')
        with ui.row().classes('card p-3 w-full items-center no-wrap').style('background:#fffaf2'):
            ui.icon('info', color='orange-8')
            ui.label(AVISO_APROV).classes('text-[13px]')
        lista = [v for v in VG() if v['etapa'] == E_PROPOSTA and em_andamento(v)]
        for v in lista:  # garante o controle (ex.: vagas migradas) e nomes atualizados
            mudou = False
            if not v['aprovacoes']:
                montar_aprovacoes(v)
                mudou = True
            mudou = sincronizar_pendentes(v) or mudou
            if mudou:
                gravar('vaga', v)
        lista = [v for v in VG() if v['etapa'] == E_PROPOSTA and em_andamento(v)]
        lista.sort(key=lambda v: not ativa(v))
        if not lista:
            with ui.element('div').classes('card w-full'):
                vazio('Nenhuma vaga em proposta no momento.')
                with ui.row().classes('w-full justify-center pb-4'):
                    ui.button('Ver vagas em andamento', on_click=lambda: ui.navigate.to('/ats')).props('flat no-caps color=indigo-7')
        with ui.column().classes('w-full gap-2'):
            for v in lista:
                ok = sum(a['ok'] for a in v['aprovacoes'])
                total = len(v['aprovacoes'])
                aberto = v['id'] in abertos
                pend = next((a for a in v['aprovacoes'] if not a['ok']), None)
                sel_c = selecionados(v)
                with ui.element('div').classes('card w-full' + ('' if ativa(v) else ' opacity-80')):
                    with ui.row().classes('w-full items-center no-wrap gap-3 px-4 py-3 cursor-pointer').on(
                            'click', lambda vid=v['id']: alternar(vid)):
                        ui.icon('expand_less' if aberto else 'expand_more', color='grey-7')
                        with ui.column().classes('gap-0 min-w-0').style('flex:1.3 1 0'):
                            ui.label(f"{v['titulo']} • {v['area']}").classes('font-bold text-[15px]')
                            ui.label(f"{codigo(v)} • Candidato: " + (', '.join(c['nome'] for c in sel_c) or 'nenhum ativo em Proposta')
                                     ).classes('muted text-xs')
                        with ui.column().classes('gap-0 min-w-0 max-lg:hidden').style('flex:1 1 0'):
                            ui.label('Próxima aprovação' if pend else 'Situação').classes('muted text-[11px]')
                            ui.label(f"{pend['papel']} — {pend['pessoa']}" if pend else 'Todas registradas').classes('text-[13px]')
                        with ui.row().classes('gap-1 no-wrap max-md:hidden'):
                            for a in v['aprovacoes']:
                                cor_p = '#2f6fde' if a['ok'] else ('#c26c00' if a is pend else '#e6e8f0')
                                ui.element('span').style(f'width:16px;height:6px;border-radius:3px;background:{cor_p}').tooltip(a['papel'])
                        sit_pill(v)
                        cor = ('#e3f6ea', '#1f9d55') if ok == total else ('#fdf0dc', '#c26c00')
                        ui.label(f'{ok}/{total}').classes('pill').style(f'background:{cor[0]};color:{cor[1]}')
                        with ui.row().classes('gap-1 no-wrap items-center').on('click.stop', lambda: None):
                            acoes_aprov(v, ok, total)
                    if aberto:
                        with ui.column().classes('w-full px-6 pb-4 gap-0').style('border-top:1px solid #f0f1f6'):
                            ui.label(f"Responsável RH: {v['responsavel'] or 'A definir'} • Registrada em {fmt(v['solicitacao'])}"
                                     ).classes('muted text-xs mt-3')
                            ui.label('Candidato: ' + (', '.join(f"{c['nome']} ({COLUNAS[c['col']][0]})" for c in sel_c)
                                                      or 'nenhum ativo em Proposta')).classes('text-[13px] mt-1')
                            fluxo(v)
        recentes = [h for h in HISTORICO if 'aprovação' in h['txt'] or 'aprovações' in h['txt']][:8]
        if recentes:
            with ui.element('div').classes('card p-4 w-full'):
                ui.label('Registros recentes').classes('font-bold')
                for h in recentes:
                    ui.label(f"{h['quando'].strftime('%d/%m %H:%M')} — {h['txt']}").classes('text-[13px] mt-1')
    with ui.column().classes('w-full gap-4'):
        corpo()
# =====================================================================
# PÁGINA — Relatórios
# =====================================================================
@ui.page('/relatorios')
def pg_relatorios():
    if (r := guarda('relatorios')) is not None:
        return r
    holder = layout('relatorios')
    def exportar():
        if negar('relatorios'):
            return
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=';')
        w.writerow(['Código', 'Vaga', 'Departamento', 'Etapa', 'Situação', 'Motivo da situação', 'Solicitante', 'Responsável',
                    'Registro', 'Conclusão', 'Candidatos ativos', 'Reprovados', 'Desistentes'])
        for v in sorted(VG(), key=lambda v: v['id']):
            cs = cands_da_vaga(v['id'])
            w.writerow([codigo(v), v['titulo'], v['area'], ETAPAS[v['etapa'] - 1], SITUACOES[sit(v)], v.get('motivo_situacao') or '',
                        v['solicitante'], v['responsavel'], fmt(v['solicitacao']), fmt(v['conclusao']) if v['conclusao'] else '',
                        sum(cand_ativo(c) for c in cs), sum(c.get('status') == ST_REPROVADO for c in cs),
                        sum(c.get('status') == ST_DESISTENTE for c in cs)])
        dados, nome = buf.getvalue().encode('utf-8-sig'), f'vagas_{hoje():%Y%m%d}.csv'
        if hasattr(ui.download, 'content'):  # NiceGUI 2.14+ / 3.x
            ui.download.content(dados, nome)
        else:
            ui.download(dados, nome)
    with titulo_secao('Relatórios', 'Indicadores calculados a partir dos dados do painel.'):
        ui.button('Exportar vagas (CSV)', icon='download', on_click=exportar).props('outline no-caps color=indigo-7')
        ui.button('Relatório por período', icon='date_range', on_click=lambda: ui.navigate.to('/relatorios/periodo')).props('outline no-caps color=indigo-7')
        ui.button('Histórico completo', icon='history', on_click=lambda: ui.navigate.to('/historico')).props('outline no-caps color=indigo-7')
    andamento = [v for v in VG() if em_andamento(v)]
    contratados = sum(c['col'] == COL_CONTRATADO for c in CS_ativos())
    with grade(None, 200).classes('mt-2'):
        kpi('schedule', COR_CONC, '#fff', 'Tempo médio de contratação', tempo_medio(), 'Ver vagas concluídas', '/?status=Concluídas')
        kpi('work_outline', COR_RECR, '#fff', 'Vagas em andamento', len(andamento), 'Ver vagas', '/')
        kpi('groups', COR_RECR, '#fff', 'Candidatos ativos', len(CS_ativos()), 'Ver candidatos', '/candidatos')
        kpi('emoji_events', COR_CONC, '#fff', 'Candidatos contratados', contratados, 'Ver contratados', f'/candidatos?col={COL_CONTRATADO}')
    def barras(titulo, dados, cor):
        mx = max([n for _, n in dados] + [1])
        with ui.element('div').classes('card p-4'):
            ui.label(titulo).classes('font-bold mb-2')
            if not dados:
                ui.label('Sem dados.').classes('muted text-[13px]')
            for nome, n in dados:
                with ui.row().classes('w-full items-center no-wrap gap-2 mt-2'):
                    ui.label(nome).classes('text-[13px] w-40 shrink-0')
                    with ui.element('div').classes('flex-1'):
                        ui.element('div').classes('barra').style(f'width:{n / mx * 100:.0f}%;min-width:{4 if n else 0}px;background:{cor}')
                    ui.label(str(n)).classes('font-semibold w-6 text-right')
    por_area = {}
    for v in andamento:
        por_area[v['area']] = por_area.get(v['area'], 0) + 1
    with grade(None, 360).classes('mt-2'):
        barras('Vagas por etapa (sem canceladas)', [(e, sum(v['etapa'] == i and not cancelada(v) for v in VG())) for i, e in enumerate(ETAPAS, 1)], '#6366f1')
        barras('Situação das vagas', [(SITUACOES[s], sum(sit(v) == s and not concluida(v) for v in VG())) for s in SITUACOES]
               + [('Concluídas', sum(concluida(v) for v in VG()))], '#9a6700')
        barras('Vagas em andamento por departamento', sorted(por_area.items(), key=lambda x: -x[1]), '#8b5cf6')
        barras('Funil de candidaturas (ativos)', [(n, sum(c['col'] == i for c in CS_ativos())) for i, (n, _) in enumerate(COLUNAS)], '#2f6fde')
        barras('Candidatos por status', [(STATUS_CAND[s], sum((c.get('status') or ST_ATIVO) == s for c in CS())) for s in STATUS_CAND], '#b42318')
        barras('Vagas por responsável', [(r, sum(v['responsavel'] == r for v in andamento)) for r in RESPONSAVEIS], '#1f9d55')
    with ui.element('div').classes('card p-4 w-full mt-2'):
        ui.label('Últimas alterações').classes('font-bold')
        if not HISTORICO:
            ui.label('Nenhuma alteração registrada.').classes('muted text-[13px] mt-1')
        for h in HISTORICO[:15]:
            ui.label(f"{h['quando'].strftime('%d/%m %H:%M')} — {h['txt']}").classes('text-[13px] mt-1')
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
        ui.notify('Usuário Developer (master): somente outro Developer pode alterá-lo.', type='warning')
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
        return 'A senha deve ter pelo menos 8 caracteres.'
    if not re.search(r'[A-Za-z]', senha) or not re.search(r'\d', senha):
        return 'A senha deve ter letras e números.'
    return None
def dlg_usuario(holder, depois, u=None):
    if negar('admin.cadastros'):
        return
    if u and protegido(u):
        return
    ativos = [c for c in CARGOS if (c['ativo'] or (u and c['id'] == u['cargo_id']))
              and (sou_dev() or c.get('perfil_padrao') != 'DEV')]
    if not ativos:
        ui.notify('Cadastre um cargo antes de cadastrar usuários.', type='warning')
        return
    e = u or {}
    eu = sessao()
    d, card = novo_dialogo(holder, 'Editar usuário' if u else 'Novo usuário', 560)
    with card:
        nome = ui.input('Nome completo *', value=e.get('nome', '')).classes('w-full').props('outlined maxlength=120')
        email = ui.input('E-mail corporativo (login) *', value=e.get('email', '')).classes('w-full').props('outlined maxlength=160')
        with ui.row().classes('w-full no-wrap'):
            cargo = ui.select({c['id']: c['nome'] for c in ativos}, value=e.get('cargo_id', ativos[0]['id']),
                              label='Cargo *').classes('flex-1').props('outlined')
            depto_sel = ui.select({None: '—', **{a: a for a in com_atual(AREAS, e.get('departamento'))}},
                                  value=e.get('departamento'), label='Departamento').classes('flex-1').props('outlined')
        perfil_ini = e.get('perfil') or (cargo_por_id(cargo.value) or {}).get('perfil_padrao') or 'CONSULTA'
        perfil = ui.select(perfis_visiveis(), value=perfil_ini,
                           label='Perfil de acesso *').classes('w-full').props('outlined')
        ajuda = ui.label('').classes('muted text-xs')
        def explicar():
            info = perfil_info(perfil.value)
            ajuda.set_text(info['descricao'] + (' • exige departamento' if info['escopo'] == 'departamento' else ''))
        def ao_trocar_cargo(ev):
            padrao = (cargo_por_id(ev.value) or {}).get('perfil_padrao')
            if padrao:
                perfil.set_value(padrao)
                ui.notify(f"Perfil ajustado para o padrão do cargo: {perfil_info(padrao)['nome']}.")
        explicar()
        perfil.on_value_change(lambda _: explicar())
        cargo.on_value_change(ao_trocar_cargo)
        ui.separator().classes('my-1')
        ui.label('Senha provisória' + (' (deixe em branco para manter a atual)' if u else '')).classes('text-[13px] font-semibold')
        senha = ui.input('Senha provisória', password=True, password_toggle_button=True).classes('w-full').props('outlined')
        ui.label('Mínimo 8 caracteres, com letras e números. O usuário troca a senha no primeiro acesso.').classes('muted text-xs')
        ativo = ui.switch('Ativo', value=e.get('ativo', True)).props('color=indigo-7')
    def salvar():
        if negar('admin.cadastros'):
            return
        n, m = (nome.value or '').strip(), (email.value or '').strip().lower()
        if len(n) < 3:
            ui.notify('Informe o nome completo.', type='warning')
            return
        if not EMAIL_OK.match(m):
            ui.notify('Informe um e-mail válido.', type='warning')
            return
        if any(x['email'] == m and x['id'] != e.get('id') for x in USUARIOS):
            ui.notify('Já existe um usuário com esse e-mail.', type='warning')
            return
        if perfil_info(perfil.value)['escopo'] == 'departamento' and not depto_sel.value:
            ui.notify(f"O perfil {perfil_info(perfil.value)['nome']} exige um departamento.", type='warning')
            return
        nova = (senha.value or '').strip()
        if nova and (erro := senha_fraca(nova)):
            ui.notify(erro, type='warning')
            return
        dados = dict(nome=n, email=m, cargo_id=cargo.value, departamento=depto_sel.value, perfil=perfil.value, ativo=bool(ativo.value))
        if dados['perfil'] == 'DEV' and not sou_dev():
            ui.notify('Somente um Developer pode atribuir o perfil Developer.', type='warning')
            return
        if u and u['perfil'] == 'ADMIN' and u['ativo'] and len(admins_ativos()) == 1 \
                and (dados['perfil'] != 'ADMIN' or not dados['ativo']):
            ui.notify('Este é o único administrador ativo. Cadastre outro antes de alterá-lo.', type='warning')
            return
        if u and eu and u['id'] == eu['id'] and not dados['ativo']:
            ui.notify('Você não pode desativar o próprio usuário.', type='warning')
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
                    ui.notify('O usuário foi salvo, mas as vagas dele mantiveram o nome antigo.', type='warning')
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
        ui.notify('Usuário salvo.' + ('' if nova or (u and u.get('tem_senha')) else ' Ele só poderá entrar após receber uma senha.'),
                  type='positive')
        depois()
    botoes(d, card, 'Salvar' if u else 'Cadastrar', salvar)
    d.open()
def dlg_cargo(holder, depois, c=None):
    if negar('admin.cadastros'):
        return
    if c and c.get('perfil_padrao') == 'DEV' and not sou_dev():
        ui.notify('O cargo Developer só pode ser alterado por um Developer.', type='warning')
        return
    e = c or {}
    d, card = novo_dialogo(holder, 'Editar cargo' if c else 'Novo cargo', 480)
    with card:
        nome = ui.input('Nome do cargo *', value=e.get('nome', '')).classes('w-full').props('outlined maxlength=80')
        desc = ui.input('Descrição', value=e.get('descricao', '')).classes('w-full').props('outlined maxlength=255')
        perfil = ui.select(perfis_visiveis(), value=e.get('perfil_padrao'),
                           label='Perfil de acesso padrão *').classes('w-full').props('outlined')
        ui.label('Sugerido ao cadastrar usuários com este cargo. Não altera usuários já cadastrados.').classes('muted text-xs')
        ativo = ui.switch('Ativo', value=e.get('ativo', True)).props('color=indigo-7')
    def salvar():
        if negar('admin.cadastros'):
            return
        n = (nome.value or '').strip()
        if len(n) < 2 or not perfil.value:
            ui.notify('Informe o nome do cargo e o perfil padrão.', type='warning')
            return
        if any(x['nome'].lower() == n.lower() and x['id'] != e.get('id') for x in CARGOS):
            ui.notify('Já existe um cargo com esse nome.', type='warning')
            return
        dados = dict(nome=n, descricao=(desc.value or '').strip(), perfil_padrao=perfil.value, ativo=bool(ativo.value))
        if dados['perfil_padrao'] == 'DEV' and not sou_dev():
            ui.notify('Somente um Developer pode usar o perfil Developer.', type='warning')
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
        ui.notify('Cargo salvo.', type='positive')
        depois()
    botoes(d, card, 'Salvar' if c else 'Cadastrar', salvar)
    d.open()
def dlg_departamento(holder, depois, dp=None):
    if negar('admin.cadastros'):
        return
    e = dp or {}
    d, card = novo_dialogo(holder, f"Editar departamento {dp['codigo']}" if dp else 'Novo departamento', 560)
    with card:
        with ui.row().classes('w-full no-wrap'):
            cod = ui.input('Código (sigla) *', value=e.get('codigo', '')).classes('w-40').props('outlined maxlength=20')
            if dp:
                cod.props('disable')
            nome = ui.input('Nome *', value=e.get('nome', '')).classes('flex-1').props('outlined maxlength=100')
        if dp:
            ui.label('O código não pode ser alterado porque identifica o departamento nas vagas.').classes('muted text-xs')
        ui.label('Aprovadores da contratação (controle — a aprovação oficial é no Approvals)').classes('text-[13px] font-semibold mt-2')
        with ui.row().classes('w-full no-wrap'):
            dir_n = ui.input('Diretor', value=e.get('diretor', '')).classes('flex-1').props('outlined maxlength=120')
            dir_e = ui.input('E-mail do Diretor', value=e.get('email_diretor', '')).classes('flex-1').props('outlined maxlength=160')
        with ui.row().classes('w-full no-wrap'):
            md_n = ui.input('MD', value=e.get('md', '')).classes('flex-1').props('outlined maxlength=120')
            md_e = ui.input('E-mail do MD', value=e.get('email_md', '')).classes('flex-1').props('outlined maxlength=160')
        ativo = ui.switch('Ativo', value=e.get('ativo', True)).props('color=indigo-7')
    def salvar():
        if negar('admin.cadastros'):
            return
        c = (cod.value or '').strip().upper()
        n = (nome.value or '').strip()
        if not CODIGO_OK.match(c) or len(n) < 2:
            ui.notify('Informe código (2 a 20 caracteres: letras, números, & / - _) e nome.', type='warning')
            return
        if not dp and depto(c):
            ui.notify('Já existe um departamento com esse código.', type='warning')
            return
        for em in (dir_e.value, md_e.value):
            if (em or '').strip() and not EMAIL_OK.match(em.strip()):
                ui.notify('Confira os e-mails informados.', type='warning')
                return
        dados = dict(codigo=c, nome=n, diretor=(dir_n.value or '').strip() or f'Diretor {c}',
                     email_diretor=(dir_e.value or '').strip().lower(), md=(md_n.value or '').strip() or f'MD {c}',
                     email_md=(md_e.value or '').strip().lower(), ativo=bool(ativo.value))
        if dp and dp['ativo'] and not dados['ativo']:
            em_uso = [v for v in VAGAS if v['area'] == c and em_andamento(v)]
            if em_uso:
                ui.notify(f'{len(em_uso)} vaga(s) em andamento usam este departamento. Elas continuam normalmente, '
                          'mas novas vagas não poderão usá-lo.', type='info', multi_line=True)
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
        ui.notify('Departamento salvo. Aprovações pendentes passam a mostrar os novos nomes.', type='positive')
        depois()
    botoes(d, card, 'Salvar' if dp else 'Cadastrar', salvar)
    d.open()
def excluir_departamento_ui(holder, dp, depois):
    if negar('admin.cadastros'):
        return
    usos = sum(v['area'] == dp['codigo'] for v in VAGAS) + sum(u['departamento'] == dp['codigo'] for u in USUARIOS)
    if usos or dp['codigo'] == (PARAM.get('depto_rh') or 'HR&GA'):
        ui.notify('Departamento em uso (vagas, usuários ou departamento do RH). Desative em vez de excluir.', type='warning')
        return
    def go():
        if _tentar(db.excluir_departamento, dp['codigo']) is None:
            return
        DEPTOS.remove(dp)
        atualizar_areas()
        log(f"Departamento excluído: {dp['codigo']}")
        depois()
    dlg_confirmar(holder, 'Excluir departamento', f"Excluir o departamento {dp['codigo']}?", 'Excluir', go)
def dlg_parametros(holder, depois):
    if negar('admin.cadastros'):
        return
    d, card = novo_dialogo(holder, 'Aprovadores gerais', 520)
    with card:
        pn = ui.input('Presidente', value=PARAM.get('presidente_nome') or 'Presidente').classes('w-full').props('outlined maxlength=120')
        pe = ui.input('E-mail do Presidente', value=PARAM.get('presidente_email') or '').classes('w-full').props('outlined maxlength=160')
        rh = ui.select(com_atual(AREAS, PARAM.get('depto_rh')), value=PARAM.get('depto_rh') or None,
                       label='Departamento do RH (fornece “RH - Diretor” e “RH - MD”)').classes('w-full').props('outlined')
    def salvar():
        email = (pe.value or '').strip().lower()
        if email and not EMAIL_OK.match(email):
            ui.notify('Confira o e-mail do Presidente.', type='warning')
            return
        if not rh.value:
            ui.notify('Escolha o departamento do RH.', type='warning')
            return
        valores = dict(presidente_nome=(pn.value or '').strip() or 'Presidente', presidente_email=email or None, depto_rh=rh.value)
        if _tentar(db.salvar_parametros, valores) is None:
            return
        PARAM.update(valores)
        log('Aprovadores gerais atualizados')
        d.close()
        ui.notify('Aprovadores gerais salvos.', type='positive')
        depois()
    botoes(d, card, 'Salvar', salvar)
    d.open()
def excluir_usuario_ui(holder, u, depois):
    if negar('admin.cadastros'):
        return
    if protegido(u):
        return
    eu = sessao()
    if eu and u['id'] == eu['id']:
        ui.notify('Você não pode excluir o próprio usuário.', type='warning')
        return
    vagas_abertas = [v for v in VAGAS if e_responsavel(v, u) and em_andamento(v)]
    if vagas_abertas:
        ui.notify(f"{u['nome']} é responsável por {len(vagas_abertas)} vaga(s) em andamento. "
                  'Troque o responsável dessas vagas ou desative o usuário.', type='warning', multi_line=True)
        return
    if u['perfil'] == 'ADMIN' and u['ativo'] and len(admins_ativos()) == 1:
        ui.notify('Não é possível excluir o único administrador ativo.', type='warning')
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
        ui.notify('Usuário excluído.')
        depois()
    dlg_confirmar(holder, 'Excluir usuário', f"Excluir {u['nome']} ({u['email']})? Esta ação não pode ser desfeita.", 'Excluir', go)
def excluir_cargo_ui(holder, c, depois):
    if negar('admin.cadastros'):
        return
    if c.get('perfil_padrao') == 'DEV' and not sou_dev():
        ui.notify('O cargo Developer só pode ser alterado por um Developer.', type='warning')
        return
    em_uso = [u['nome'] for u in USUARIOS if u['cargo_id'] == c['id']]
    if em_uso:
        ui.notify(f"O cargo “{c['nome']}” está em uso por {len(em_uso)} usuário(s): {', '.join(em_uso[:3])}"
                  + ('…' if len(em_uso) > 3 else '') + '. Troque o cargo deles ou desative o cargo.', type='warning', multi_line=True)
        return
    def go():
        if _tentar(db.excluir_cargo, c['id']) is None:
            return
        CARGOS.remove(c)
        log(f"Cargo excluído: {c['nome']}")
        ui.notify('Cargo excluído.')
        depois()
    dlg_confirmar(holder, 'Excluir cargo', f"Excluir o cargo “{c['nome']}”?", 'Excluir', go)
def alternar_ativo(registro, tipo, depois):
    if negar('admin.cadastros'):
        return
    if tipo == 'Usuário' and protegido(registro):
        return
    if tipo == 'Cargo' and registro.get('perfil_padrao') == 'DEV' and not sou_dev():
        ui.notify('O cargo Developer só pode ser alterado por um Developer.', type='warning')
        return
    eu = sessao()
    if tipo == 'Usuário' and registro['ativo']:
        if eu and registro['id'] == eu['id']:
            ui.notify('Você não pode desativar o próprio usuário.', type='warning')
            return
        if registro['perfil'] == 'ADMIN' and len(admins_ativos()) == 1:
            ui.notify('Não é possível desativar o único administrador ativo.', type='warning')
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
    ui.label('Ativo' if ativo else 'Inativo').classes('pill').style(
        'background:#e3f6ea;color:#1f9d55' if ativo else 'background:#eef0f7;color:#6b6a85')
PRESIDENCIA = '__PRESIDENCIA__'
def item_sub(icone, titulo, sub, n, on, ao_clicar, inativo=False):
    with ui.element('div').classes('nav-item' + (' nav-on' if on else '')).style(
            'height:auto;padding-top:6px;padding-bottom:6px' + (';opacity:.6' if inativo else '')).on('click', ao_clicar):
        ui.icon(icone).classes('nav-ic')
        with ui.column().classes('gap-0 flex-1 min-w-0'):
            ui.label(titulo).classes('nav-lbl font-semibold')
            ui.label((sub or '') + (' • inativo' if inativo else '')).classes('nav-lbl muted text-[11px]')
        if n:
            ui.label(str(n)).classes('sub-badge').tooltip('Vagas em andamento')
def pessoa_card(papel, nome, email):
    with ui.row().classes('card p-3 items-center no-wrap gap-3 w-full'):
        avatar(nome or papel)
        with ui.column().classes('gap-0 min-w-0'):
            ui.label(papel).classes('muted text-[11px]')
            ui.label(nome or '—').classes('font-semibold text-[14px]')
            ui.label(email or 'sem e-mail').classes('muted text-xs')
def detalhe_presidencia(holder, atualizar):
    cod_rh = PARAM.get('depto_rh') or 'HR&GA'
    rh = depto(cod_rh) or {}
    with ui.element('div').classes('card p-4 w-full'):
        with ui.row().classes('w-full items-center no-wrap gap-3'):
            with ui.element('div').classes('icbox').style('background:#e3edfd'):
                ui.icon('account_balance').style(f'color:{COR_RECR}').classes('text-2xl')
            with ui.column().classes('gap-0 flex-1 min-w-0'):
                ui.label('Presidência').classes('text-[20px] font-bold')
                ui.label('Última etapa do controle de aprovações da contratação.').classes('muted text-[13px]')
            ui.button('Editar', icon='edit', on_click=lambda: dlg_parametros(holder, atualizar)).props('no-caps outline color=indigo-7')
        with grade(None, 240).classes('mt-3'):
            pessoa_card('Presidente', PARAM.get('presidente_nome') or 'Presidente', PARAM.get('presidente_email'))
            pessoa_card(f'RH - Diretor ({cod_rh})', rh.get('diretor'), rh.get('email_diretor'))
            pessoa_card(f'RH - MD ({cod_rh})', rh.get('md'), rh.get('email_md'))
        ui.label(f'Departamento do RH: {cod_rh}. Ele fornece “RH - Diretor” e “RH - MD” para todas as vagas.').classes('muted text-xs mt-2')
    with grade(None, 200):
        kpi('apartment', COR_RECR, '#fff', 'Departamentos ativos', sum(1 for x in DEPTOS if x['ativo']),
            'Escolha um no menu ao lado', lambda: None)
        kpi('work_outline', COR_RECR, '#fff', 'Vagas em andamento', sum(1 for v in VAGAS if em_andamento(v)), 'Ver visão geral', '/')
        kpi('fact_check', COR_APROV, '#fff', 'Em aprovação da contratação',
            sum(1 for v in VAGAS if v['etapa'] == E_PROPOSTA and em_andamento(v)), 'Ver aprovações', '/aprovacoes')
def detalhe_departamento(holder, x, atualizar):
    if not x:
        vazio('Departamento não encontrado.')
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
                        ui.label('Departamento do RH').classes('pill').style('background:#e3edfd;color:#2f6fde')
                ui.label(x['nome']).classes('muted text-[13px]')
            ui.button('Editar', icon='edit', on_click=lambda: dlg_departamento(holder, atualizar, x)).props('no-caps outline color=indigo-7')
            with ui.button(icon='more_horiz').props('flat dense round'):
                with ui.menu():
                    ui.menu_item('Desativar' if x['ativo'] else 'Ativar', lambda: alternar_ativo(x, 'Departamento', atualizar))
                    ui.separator()
                    ui.menu_item('Excluir', lambda: excluir_departamento_ui(holder, x, atualizar))
        with grade(None, 240).classes('mt-3'):
            pessoa_card('Diretor', x['diretor'], x['email_diretor'])
            pessoa_card('MD', x['md'], x['email_md'])
    with ui.element('div').classes('card p-4 w-full'):
        ui.label('Ordem do controle de aprovações da contratação').classes('font-bold')
        ui.label('Vale para vagas deste departamento. A aprovação oficial acontece no Approvals.').classes('muted text-xs')
        with grade(None, 190).classes('mt-2'):
            for i, (papel, pessoa) in enumerate(aprovadores(dict(area=x['codigo'], responsavel='')), 1):
                with ui.row().classes('items-start no-wrap gap-2'):
                    ui.label(str(i)).classes('num').style('background:#eef0f7;color:#1f1d3a;width:28px;height:28px;font-size:13px')
                    with ui.column().classes('gap-0 min-w-0'):
                        ui.label(papel).classes('font-semibold text-[13px]')
                        ui.label(pessoa).classes('muted text-xs')
    with ui.element('div').classes('card p-4 w-full'):
        ui.label(f'Vagas em andamento ({len(vagas_d)})').classes('font-bold')
        if not vagas_d:
            ui.label('Nenhuma vaga em andamento neste departamento.').classes('muted text-[13px] mt-1')
        for v in vagas_d:
            with ui.row().classes('w-full items-center no-wrap gap-2 py-2 cursor-pointer row-hover').style(
                    'border-bottom:1px solid #f0f1f6').on('click', lambda v=v: ui.navigate.to(f"/?vaga_sel={v['id']}")):
                with ui.column().classes('gap-0 flex-1 min-w-0'):
                    ui.label(v['titulo']).classes('font-semibold text-[13px]')
                    ui.label(f"{codigo(v)} • Responsável RH: {v['responsavel'] or 'A definir'}").classes('muted text-[11px]')
                pill(v['etapa'])
                sit_pill(v)
    with ui.element('div').classes('card p-4 w-full'):
        ui.label(f'Usuários do departamento ({len(usuarios_d)})').classes('font-bold')
        if not usuarios_d:
            ui.label('Nenhum usuário do portal neste departamento.').classes('muted text-[13px] mt-1')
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
            ui.label('PRESIDÊNCIA').classes('nav-sec')
            item_sub('account_balance', 'Presidência', PARAM.get('presidente_nome') or 'Presidente', None,
                     sel == PRESIDENCIA, lambda: escolher(PRESIDENCIA))
            ui.label(f'DEPARTAMENTOS ({len(lista)})').classes('nav-sec')
            for x in lista:
                n = sum(1 for v in VAGAS if v['area'] == x['codigo'] and em_andamento(v))
                item_sub(ICONES.get(x['codigo'], 'apartment'), x['codigo'], x['nome'], n, sel == x['codigo'],
                         lambda c=x['codigo']: escolher(c), inativo=not x['ativo'])
            if not lista:
                ui.label('Nenhum departamento para os filtros.').classes('muted text-xs px-3 py-2')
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
            ui.notify('Nenhuma alteração para salvar.')
            return
        for p in alterados:
            if _tentar(db.salvar_permissoes_perfil, p, rascunho[p]) is None:
                return
            MATRIZ[p] = dict(rascunho[p])
            log(f"Permissões alteradas: {perfil_info(p)['nome']}")
        atualizar_responsaveis()
        ui.notify(f'Permissões salvas ({len(alterados)} perfil(is)).', type='positive')
        rascunho.clear()
        corpo.refresh()
    @ui.refreshable
    def corpo():
        aba_atual = st['aba']
        botao = {'usuarios': ('Novo usuário', lambda: dlg_usuario(holder, atualizar)),
                 'cargos': ('Novo cargo', lambda: dlg_cargo(holder, atualizar)),
                 'departamentos': ('Novo departamento', lambda: dlg_departamento(holder, atualizar)),
                 'permissoes': None}[aba_atual]
        titulo_secao('Cadastros', 'Usuários, cargos, departamentos e o que cada perfil de acesso pode fazer.', botao)
        with ui.row().classes('gap-2 items-center w-full'):
            for chave, rot in (('usuarios', f'Usuários ({len(USUARIOS)})'), ('cargos', f'Cargos ({len(CARGOS)})'),
                               ('departamentos', f'Departamentos ({len(DEPTOS)})'), ('permissoes', 'Perfis e permissões')):
                ui.button(rot, on_click=lambda k=chave: trocar(k)).props(
                    'no-caps rounded ' + ('unelevated color=indigo-7' if aba_atual == chave else 'outline color=indigo-7'))
            ui.space()
            if aba_atual == 'usuarios':
                ui.select({'Todos': 'Todos', **{p['codigo']: p['nome'] for p in PERFIS_DB}}, value=st['perfil'], label='Perfil',
                          on_change=lambda e: (st.update(perfil=e.value), corpo.refresh())).props('outlined dense').classes('w-52 bg-white')
            if aba_atual != 'permissoes':
                ui.select(['Todos', 'Ativos', 'Inativos'], value=st['status'], label='Status',
                          on_change=lambda e: (st.update(status=e.value), corpo.refresh())).props('outlined dense').classes('w-32 bg-white')
        filtro_status = lambda r: st['status'] == 'Todos' or r['ativo'] == (st['status'] == 'Ativos')
        termo = st['busca'].lower()
        with ui.element('div').classes('card p-4 w-full'):
            if aba_atual == 'usuarios':
                lista = [u for u in USUARIOS if filtro_status(u) and (st['perfil'] == 'Todos' or u['perfil'] == st['perfil'])
                         and (not termo or termo in f"{u['nome']} {u['email']} {cargo_nome(u['cargo_id'])} {u['departamento'] or ''}".lower())]
                g = tabela(['Usuário', 'Cargo', 'Perfil de acesso', 'Depto.', 'Acesso', 'Status', ''],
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
                                    ui.label('Developer • master').classes('pill').style('background:#1f1d3a;color:#fff')
                            else:
                                ui.label(perfil_info(u['perfil'])['nome']).classes('td')
                            ui.label(u['departamento'] or '—').classes('td')
                            if not u['tem_senha']:
                                ui.label('Sem senha').classes('td').style('color:#c26c00')
                            elif u['trocar_senha']:
                                ui.label('1º acesso pendente').classes('td').style('color:#c26c00')
                            else:
                                ui.label(u['ultimo_acesso'].strftime('%d/%m %H:%M') if u['ultimo_acesso'] else 'Nunca entrou').classes('td muted')
                            with ui.element('div').classes('td'):
                                status_pill(u['ativo'])
                            with ui.element('div').classes('td'):
                                with ui.button(icon='more_horiz').props('flat dense round'):
                                    with ui.menu():
                                        ui.menu_item('Editar / redefinir senha', lambda u=u: dlg_usuario(holder, atualizar, u))
                                        ui.menu_item('Desativar' if u['ativo'] else 'Ativar',
                                                     lambda u=u: alternar_ativo(u, 'Usuário', atualizar))
                                        ui.separator()
                                        ui.menu_item('Excluir', lambda u=u: excluir_usuario_ui(holder, u, atualizar))
                if not lista:
                    vazio('Nenhum usuário para os filtros selecionados.')
                ui.label(f'{len(lista)} usuário(s)').classes('muted text-[13px] mt-2')
            elif aba_atual == 'cargos':
                lista = [c for c in CARGOS if filtro_status(c) and (not termo or termo in f"{c['nome']} {c['descricao']}".lower())]
                g = tabela(['Cargo', 'Descrição', 'Perfil padrão', 'Usuários', 'Status', ''], '1.6fr 1.8fr 1.3fr .7fr .7fr 44px')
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
                                        ui.menu_item('Editar', lambda c=c: dlg_cargo(holder, atualizar, c))
                                        ui.menu_item('Desativar' if c['ativo'] else 'Ativar',
                                                     lambda c=c: alternar_ativo(c, 'Cargo', atualizar))
                                        ui.separator()
                                        ui.menu_item('Excluir', lambda c=c: excluir_cargo_ui(holder, c, atualizar))
                if not lista:
                    vazio('Nenhum cargo para os filtros selecionados.')
                ui.label(f'{len(lista)} cargo(s) • cargos inativos não aparecem para novos usuários').classes('muted text-[13px] mt-2')
            elif aba_atual == 'departamentos':
                painel_departamentos(holder, st, atualizar, filtro_status, termo)
            else:
                for p in PERFIS_DB:
                    rascunho.setdefault(p['codigo'], dict(MATRIZ.get(p['codigo'], {})))
                with ui.row().classes('w-full items-center gap-2'):
                    ui.icon('info', color='indigo-6')
                    ui.label('Total: em qualquer vaga visível. Restrito: RH → só nas vagas que conduz; '
                             'Gestor/MD → só nas vagas do seu departamento. Developer e Administrador sempre têm acesso total.'
                             ).classes('text-[13px] flex-1')
                    ui.button('Salvar permissões', icon='save', on_click=salvar_matriz).props('no-caps unelevated color=indigo-7')
                larg = '2.2fr ' + ' '.join(['1fr'] * len(PERFIS_DB))
                with ui.element('div').classes('w-full overflow-x-auto mt-3'):
                    with ui.element('div').classes('min-w-[980px]').style(f'display:grid;grid-template-columns:{larg}'):
                        ui.label('Permissão').classes('th')
                        for p in PERFIS_DB:
                            with ui.column().classes('th gap-0'):
                                ui.label(p['nome'])
                                ui.label('por departamento' if p['escopo'] == 'departamento' else 'todas as vagas').classes('muted text-[10px] font-normal')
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
                                        ui.label('Total').classes('muted text-[13px]')
                                        continue
                                    def mudar(ev, cod=cod, k=perm['codigo']):
                                        if ev.value:
                                            rascunho[cod][k] = ev.value
                                        else:
                                            rascunho[cod].pop(k, None)
                                    ui.select(ALCANCES, value=rascunho[cod].get(perm['codigo']), on_change=mudar
                                              ).props('dense outlined options-dense').classes('w-full')
                pendentes = [p for p, m in rascunho.items() if p not in ('ADMIN', 'DEV') and m != MATRIZ.get(p, {})]
                ui.label('Alterações valem para todos os usuários do perfil assim que forem salvas.').classes('muted text-[13px] mt-2')
                if pendentes:
                    ui.label('Há alterações não salvas.').classes('text-[13px]').style('color:#c26c00')
    with ui.column().classes('w-full gap-3'):
        busca = ui.input(placeholder='Buscar por nome, e-mail, cargo, código ou departamento...',
                         on_change=lambda e: (st.update(busca=(e.value or '').strip()), corpo.refresh())).props(
            'outlined dense clearable debounce=300').classes('w-full max-w-md bg-white')
        with busca.add_slot('prepend'):
            ui.icon('search')
        corpo()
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
    with ui.column().classes('w-full items-center justify-center').style('min-height:90vh'):
        with ui.element('div').classes('card p-8 w-[420px] max-w-[95vw]'):
            with ui.row().classes('items-center gap-3 mb-4 no-wrap'):
                with ui.element('div').classes('icbox').style('background:linear-gradient(135deg,#6d5dfc,#8b5cf6)'):
                    ui.icon('groups', color='white').classes('text-3xl')
                with ui.column().classes('gap-0'):
                    ui.label('Central de RH').classes('text-[20px] font-bold')
                    ui.label('Recrutamento & Seleção • MCB - HR&GA').classes('muted text-sm')
            conteudo()
@ui.page('/login')
def pg_login():
    if sessao():
        return RedirectResponse('/')
    def formulario_login():
        ui.label('Entrar').classes('text-[18px] font-bold')
        email = ui.input('E-mail corporativo').classes('w-full').props('outlined autofocus')
        senha = ui.input('Senha', password=True, password_toggle_button=True).classes('w-full').props('outlined')
        def tentar():
            m = (email.value or '').strip().lower()
            n, ate = FALHAS.get(m, (0, 0))
            if ate > time.time():
                registrar_acesso('login_bloqueado', 'Tentativa durante o bloqueio', email=m)
                ui.notify(f'Muitas tentativas. Aguarde {int(ate - time.time()) // 60 + 1} min.', type='warning')
                return
            uid = db.autenticar(m, senha.value or '')
            if not uid:
                n += 1
                FALHAS[m] = (0, time.time() + BLOQUEIO_SEG) if n >= MAX_TENTATIVAS else (n, 0)
                registrar_acesso('login_falha', 'Senha incorreta, usuário inexistente ou inativo'
                                 + (' — conta bloqueada por 5 min' if n >= MAX_TENTATIVAS else ''), email=m)
                ui.notify('E-mail ou senha inválidos, ou usuário inativo.', type='negative')
                return
            FALHAS.pop(m, None)
            entrar(uid)
        senha.on('keydown.enter', tentar)
        ui.button('Entrar', on_click=tentar).props('no-caps unelevated color=indigo-7').classes('w-full mt-2')
        ui.label('Esqueceu a senha? Peça a um administrador para redefini-la.').classes('muted text-xs mt-2')
    def formulario_primeiro_acesso():
        ui.label('Primeiro acesso').classes('text-[18px] font-bold')
        ui.label('Nenhum usuário com senha foi encontrado. Crie o administrador do sistema.').classes('muted text-[13px]')
        nome = ui.input('Nome completo').classes('w-full').props('outlined')
        email = ui.input('E-mail corporativo').classes('w-full').props('outlined')
        s1 = ui.input('Senha', password=True, password_toggle_button=True).classes('w-full').props('outlined')
        s2 = ui.input('Confirmar senha', password=True).classes('w-full').props('outlined')
        def criar():
            if db.existe_login():  # alguém concluiu antes
                ui.navigate.to('/login')
                return
            n, m = (nome.value or '').strip(), (email.value or '').strip().lower()
            if len(n) < 3 or not EMAIL_OK.match(m):
                ui.notify('Informe nome e e-mail válidos.', type='warning')
                return
            if (erro := senha_fraca(s1.value)) or s1.value != s2.value:
                ui.notify(erro or 'As senhas não conferem.', type='warning')
                return
            cargo = next((c for c in CARGOS if c['perfil_padrao'] == 'ADMIN'), CARGOS[0] if CARGOS else None)
            if not cargo:
                ui.notify('Nenhum cargo cadastrado. Rode a migração 0004.', type='negative')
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
        ui.button('Criar administrador e entrar', on_click=criar).props('no-caps unelevated color=indigo-7').classes('w-full mt-2')
    tela_login(formulario_login if db.existe_login() else formulario_primeiro_acesso)
@ui.page('/trocar-senha')
def pg_trocar_senha():
    u = sessao()
    if not u:
        return RedirectResponse('/login')
    def formulario():
        obrig = u['trocar_senha']
        ui.label('Definir nova senha' if obrig else 'Trocar senha').classes('text-[18px] font-bold')
        if obrig:
            ui.label('Sua senha é provisória. Crie uma senha pessoal para continuar.').classes('muted text-[13px]')
        atual = ui.input('Senha atual' + (' (provisória)' if obrig else ''), password=True).classes('w-full').props('outlined')
        s1 = ui.input('Nova senha', password=True, password_toggle_button=True).classes('w-full').props('outlined')
        s2 = ui.input('Confirmar nova senha', password=True).classes('w-full').props('outlined')
        ui.label('Mínimo 8 caracteres, com letras e números.').classes('muted text-xs')
        def salvar():
            if not db.autenticar(u['email'], atual.value or ''):
                ui.notify('Senha atual incorreta.', type='negative')
                return
            if (erro := senha_fraca(s1.value)) or s1.value != s2.value:
                ui.notify(erro or 'As senhas não conferem.', type='warning')
                return
            if s1.value == atual.value:
                ui.notify('A nova senha deve ser diferente da atual.', type='warning')
                return
            if _tentar(db.definir_senha, u['id'], s1.value, False) is None:
                return
            u.update(trocar_senha=False, tem_senha=True)
            log('Senha alterada pelo próprio usuário')
            ui.notify('Senha alterada.', type='positive')
            ui.navigate.to('/')
        with ui.row().classes('w-full justify-end gap-2 mt-2'):
            if not obrig:
                ui.button('Cancelar', on_click=lambda: ui.navigate.to('/')).props('flat no-caps')
            else:
                ui.button('Sair', on_click=sair).props('flat no-caps')
            ui.button('Salvar senha', on_click=salvar).props('no-caps unelevated color=indigo-7')
    tela_login(formulario)
def segredo_sessao():
    """Chave que assina o cookie de sessão. Fica em .segredo_sessao (não versionar) ou em RH_SEGREDO."""
    if os.environ.get('RH_SEGREDO'):
        return os.environ['RH_SEGREDO']
    arq = Path(__file__).with_name('.segredo_sessao')
    if not arq.exists():
        arq.write_text(secrets.token_hex(32), encoding='utf-8')
    return arq.read_text(encoding='utf-8').strip()
def iniciar_dados():
    try:
        db.carregar_departamentos(DEPTOS)
        db.carregar_parametros(PARAM)
        atualizar_areas()
        db.carregar(VAGAS, CANDIDATOS, ENTREVISTAS, HISTORICO)
        db.carregar_pessoas(PESSOAS, OBS)
        db.carregar_anexos(ANEXOS)
        db.carregar_pareceres(PARECERES)
        db.carregar_propostas(PROPOSTAS)
        db.carregar_obs_vaga(OBS_VAGA)
        db.carregar_acesso(PERFIS_DB, PERMISSOES_DB, MATRIZ)
        db.carregar_cadastros(USUARIOS, CARGOS)
        atualizar_responsaveis()
    except Exception as erro:  # noqa: BLE001
        sys.exit(f'Não foi possível ler o MySQL: {erro}\n'
                 'Confira o usuário/senha do MySQL e se as migrações foram aplicadas (alembic upgrade head).')
    if '--exemplo' in sys.argv:
        if VAGAS:
            sys.exit('O banco já tem vagas; os dados de exemplo não foram carregados.')
        vagas, cands, ents = dados_exemplo()
        pessoas = []
        for c in cands:  # uma pessoa por e-mail
            p = next((x for x in pessoas if x['email'] == c['email']), None)
            if not p:
                p = dict(id=len(pessoas) + 1, nome=c['nome'], email=c['email'], telefone='', linkedin='',
                         tags=list(c['tags']), resumo='', criado_em=c['data'], versao=1)
                pessoas.append(p)
            c['pessoa_id'] = p['id']
        db.carga_inicial(vagas, cands, ents, pessoas)
        PESSOAS.extend(pessoas)
        VAGAS.extend(vagas)
        CANDIDATOS.extend(cands)
        ENTREVISTAS.extend(ents)
        print(f'Dados de exemplo gravados: {len(VAGAS)} vagas, {len(CANDIDATOS)} candidatos, {len(ENTREVISTAS)} entrevistas.')
    for v in VAGAS:  # vagas que chegaram à proposta antes da v0.12 ganham o controle de aprovações
        if v['etapa'] == E_PROPOSTA and not v['aprovacoes']:
            montar_aprovacoes(v)
            gravar('vaga', v)
    print(f'MySQL: {len(DEPTOS)} departamentos, {len(VAGAS)} vagas, {len(CANDIDATOS)} candidatos, '
          f'{len(ENTREVISTAS)} entrevistas carregados.')
async def _laco_integracao():
    while True:
        await asyncio.sleep(60)
        try:
            if integracao_ativa():
                await processar_fila_async()
        except Exception as erro:  # noqa: BLE001
            print('Integração de agenda:', erro)
app.on_startup(lambda: background_tasks.create(_laco_integracao(), name='integracao_agenda'))
if __name__ in {'__main__', '__mp_main__'}:
    iniciar_dados()
    ui.run(host='127.0.0.1', port=8080, title='Central de RH', reload=False, show=False, favicon='👥',
           storage_secret=segredo_sessao())
