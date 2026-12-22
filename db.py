"""Persistência MySQL da Central de RH (PyMySQL).

A URL de conexão é lida, nesta ordem, de:
  1. variável de ambiente DATABASE_URL
  2. arquivo .env (linha DATABASE_URL=...)
  3. alembic.ini (sqlalchemy.url)
Se nenhuma existir, usa MYSQL_HOST/MYSQL_PORT/MYSQL_USER/MYSQL_DATABASE
(padrão: localhost, 3306, root, central_rh) e pede a senha no terminal,
como o Alembic faz (ou lê MYSQL_PASSWORD, se definida).

v0.11: gravação por registro (vaga, candidato, entrevista) com controle de versão.
v0.12: departamentos (diretor/MD), parâmetros (Presidente, depto. de RH) e vínculo
       de solicitante/responsável das vagas com usuários.
v0.24: LGPD — retenção, exclusão a pedido do titular, anonimização e fila de exclusão de arquivos.
v0.15: cadastro único de candidatos (pessoas), candidaturas ligadas à pessoa e observações.
v0.13: situação da vaga (ativa / em espera / cancelada) e status do candidato
       (ativo / reprovado / desistente), com motivo.
"""
import configparser
import getpass
import hashlib
import hmac
import calendar
import os
import re
import secrets
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import unquote, urlparse

import pymysql

BASE = Path(__file__).resolve().parent


class Conflito(Exception):
    """O registro foi alterado (ou excluído) por outra pessoa desde que foi lido."""


def _url():
    url = os.environ.get('DATABASE_URL')
    env = BASE / '.env'
    if not url and env.exists():
        for linha in env.read_text(encoding='utf-8').splitlines():
            linha = linha.strip()
            if linha.startswith('DATABASE_URL') and '=' in linha:
                url = linha.split('=', 1)[1].strip().strip('"').strip("'")
    ini = BASE / 'alembic.ini'
    if not url and ini.exists():
        cp = configparser.ConfigParser(interpolation=None)
        cp.read(ini, encoding='utf-8')
        url = cp.get('alembic', 'sqlalchemy.url', fallback=None)
    return url if url and '://' in url and 'driver://' not in url else None


_PARAMS = None


def _parametros():
    global _PARAMS
    if _PARAMS is None:
        url = _url()
        if url:
            u = urlparse(url)
            _PARAMS = dict(host=u.hostname or 'localhost', port=u.port or 3306,
                           user=unquote(u.username or ''), password=unquote(u.password or ''),
                           database=u.path.lstrip('/'))
        else:
            senha = os.environ.get('MYSQL_PASSWORD')
            if senha is None:
                senha = getpass.getpass('Senha do MySQL: ')
            _PARAMS = dict(host=os.environ.get('MYSQL_HOST', 'localhost'),
                           port=int(os.environ.get('MYSQL_PORT', '3306')),
                           user=os.environ.get('MYSQL_USER', 'root'), password=senha,
                           database=os.environ.get('MYSQL_DATABASE', 'central_rh'))
    return _PARAMS


def _conectar_mysql():
    return pymysql.connect(**_parametros(), charset='utf8mb4', autocommit=False)


CONECTAR = _conectar_mysql  # substituível em testes


def _transacao(funcao):
    """Executa funcao(cur) numa transação; commit no sucesso, rollback em qualquer erro."""
    con = CONECTAR()
    try:
        cur = con.cursor()
        r = funcao(cur)
        con.commit()
        return r
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def _consulta(sql, params=()):
    con = CONECTAR()
    try:
        cur = con.cursor()
        cur.execute(sql, params)
        return cur.fetchall()
    finally:
        con.close()


# ---------------------------------------------------------------------
# Leitura
# ---------------------------------------------------------------------
_SQL_VAGA = ('SELECT id, titulo, area, solicitante, responsavel, motivo, posicoes, local, descricao, etapa, '
             'data_solicitacao, data_inicio, data_publicacao, data_conclusao, versao, solicitante_id, responsavel_id, '
             'situacao, motivo_situacao, tipo_contrato, prioridade, prazo, salario_min, salario_max, data_etapa FROM vagas')
_SQL_CAND = 'SELECT id, nome, email, vaga_id, etapa, data_etapa, competencias, versao, status, motivo_saida, pessoa_id FROM candidatos'
_SQL_ENT = ('SELECT id, candidato_id, data, hora_inicio, hora_fim, tipo, link_teams, versao, modalidade, local_presencial, '
            'ext_provedor, ext_evento_id, ext_status, ext_sincronizado_em FROM entrevistas')


def _ler_vagas(cur, where='', params=()):
    cur.execute('SELECT vaga_id, item, concluido FROM vaga_checklist' + where.replace('id', 'vaga_id'), params)
    chk = {}
    for vid, item, ok in cur.fetchall():
        chk.setdefault(vid, [False] * 5)[item] = bool(ok)
    cur.execute('SELECT vaga_id, papel, pessoa, aprovado, data_aprovacao FROM vaga_aprovacoes'
                + where.replace('id', 'vaga_id') + ' ORDER BY vaga_id, ordem', params)
    apr = {}
    for vid, papel, pessoa, ok, dt in cur.fetchall():
        apr.setdefault(vid, []).append(dict(papel=papel, pessoa=pessoa, ok=bool(ok), data=dt))
    cur.execute(_SQL_VAGA + where, params)
    return [dict(id=r[0], titulo=r[1], area=r[2], solicitante=r[3] or '', responsavel=r[4] or '',
                 motivo=r[5] or '', posicoes=r[6] or 1, local=r[7] or '', descricao=r[8] or '',
                 etapa=r[9], solicitacao=r[10], inicio=r[11], publicada=r[12], conclusao=r[13], versao=r[14],
                 solicitante_id=r[15], responsavel_id=r[16], situacao=r[17] or 'ativa', motivo_situacao=r[18] or '',
                 tipo_contrato=r[19] or '', prioridade=r[20] or 'normal', prazo=r[21],
                 salario_min=float(r[22]) if r[22] is not None else None,
                 salario_max=float(r[23]) if r[23] is not None else None, data_etapa=r[24],
                 checklist=chk.get(r[0], [False] * 5), aprovacoes=apr.get(r[0], []))
            for r in cur.fetchall()]


def _ler_cands(cur, where='', params=()):
    cur.execute(_SQL_CAND + where, params)
    return [dict(id=r[0], nome=r[1], email=r[2] or '', vaga_id=r[3], col=r[4], data=r[5],
                 tags=[t for t in (r[6] or '').split(';') if t], versao=r[7],
                 status=r[8] or 'ativo', motivo_saida=r[9] or '', pessoa_id=r[10]) for r in cur.fetchall()]


def _ler_ents(cur, where='', params=()):
    cur.execute(_SQL_ENT + where, params)
    ents = [dict(id=r[0], cand_id=r[1], data=r[2], inicio=r[3], fim=r[4], tipo=r[5], teams=r[6] or '', versao=r[7],
                 modalidade=r[8] or 'teams', local=r[9] or '', ext_provedor=r[10] or '', ext_evento_id=r[11] or '',
                 ext_status=r[12] or '', ext_sinc=r[13], entrevistadores=[]) for r in cur.fetchall()]
    if ents:
        por_id = {e['id']: e for e in ents}
        marcas = ', '.join(['%s'] * len(por_id))
        cur.execute(f'SELECT entrevista_id, usuario_id FROM entrevista_entrevistadores WHERE entrevista_id IN ({marcas})',
                    tuple(por_id))
        for eid, uid in cur.fetchall():
            por_id[eid]['entrevistadores'].append(uid)
    return ents
def carregar(VAGAS, CANDIDATOS, ENTREVISTAS, HISTORICO):
    """Preenche as listas da aplicação (in place) com o conteúdo do banco."""
    con = CONECTAR()
    try:
        cur = con.cursor()
        VAGAS[:] = _ler_vagas(cur)
        CANDIDATOS[:] = _ler_cands(cur)
        ENTREVISTAS[:] = _ler_ents(cur)
        cur.execute('SELECT id, quando, vaga_id, texto FROM historico ORDER BY quando DESC, id DESC LIMIT 500')
        HISTORICO[:] = [dict(db_id=r[0], quando=r[1], vaga_id=r[2], txt=r[3]) for r in cur.fetchall()]
    finally:
        con.close()


def ler_vaga(vid):
    con = CONECTAR()
    try:
        r = _ler_vagas(con.cursor(), ' WHERE id = %s', (vid,))
        return r[0] if r else None
    finally:
        con.close()


def ler_candidato(cid):
    con = CONECTAR()
    try:
        r = _ler_cands(con.cursor(), ' WHERE id = %s', (cid,))
        return r[0] if r else None
    finally:
        con.close()


def ler_entrevista(eid):
    con = CONECTAR()
    try:
        r = _ler_ents(con.cursor(), ' WHERE id = %s', (eid,))
        return r[0] if r else None
    finally:
        con.close()


# ---------------------------------------------------------------------
# Gravação por registro (com controle de versão)
# ---------------------------------------------------------------------
_COLS_VAGA = ('titulo', 'area', 'solicitante', 'responsavel', 'motivo', 'posicoes', 'local', 'descricao',
              'etapa', 'data_solicitacao', 'data_inicio', 'data_publicacao', 'data_conclusao',
              'solicitante_id', 'responsavel_id', 'situacao', 'motivo_situacao',
              'tipo_contrato', 'prioridade', 'prazo', 'salario_min', 'salario_max', 'data_etapa')
_COLS_CAND = ('nome', 'email', 'vaga_id', 'etapa', 'data_etapa', 'competencias', 'status', 'motivo_saida', 'pessoa_id')
_COLS_ENT = ('candidato_id', 'data', 'hora_inicio', 'hora_fim', 'tipo', 'link_teams', 'modalidade', 'local_presencial')


def _valores_vaga(v):
    return (v['titulo'], v['area'], v['solicitante'], v['responsavel'], v['motivo'], int(v['posicoes']),
            v['local'], v['descricao'], v['etapa'], v['solicitacao'], v['inicio'], v['publicada'], v['conclusao'],
            v.get('solicitante_id'), v.get('responsavel_id'), v.get('situacao') or 'ativa',
            (v.get('motivo_situacao') or '')[:255] or None,
            v.get('tipo_contrato') or None, v.get('prioridade') or 'normal', v.get('prazo'),
            v.get('salario_min'), v.get('salario_max'), v.get('data_etapa'))


def _valores_cand(c):
    return (c['nome'], c['email'], c['vaga_id'], c['col'], c['data'], ';'.join(c['tags'])[:500],
            c.get('status') or 'ativo', (c.get('motivo_saida') or '')[:255] or None, c.get('pessoa_id'))


def _valores_ent(e):
    return (e['cand_id'], e['data'], e['inicio'], e['fim'], e['tipo'], e['teams'],
            e.get('modalidade') or 'teams', (e.get('local') or '')[:160] or None)


def _upsert(cur, tabela, colunas, valores, reg):
    """UPDATE com checagem de versão (registro existente) ou INSERT (novo). Retorna (id, nova_versao)."""
    if reg.get('id'):
        cur.execute(f'UPDATE {tabela} SET ' + ', '.join(f'{c} = %s' for c in colunas)
                    + ', versao = versao + 1 WHERE id = %s AND versao = %s', valores + (reg['id'], reg.get('versao', 1)))
        if cur.rowcount != 1:
            raise Conflito(tabela)
        return reg['id'], reg.get('versao', 1) + 1
    cur.execute(f'INSERT INTO {tabela} (' + ', '.join(colunas) + ', versao) VALUES ('
                + ', '.join(['%s'] * len(colunas)) + ', 1)', valores)
    return cur.lastrowid, 1


def _filhos_vaga(cur, vid, v):
    cur.execute('DELETE FROM vaga_checklist WHERE vaga_id = %s', (vid,))
    cur.executemany('INSERT INTO vaga_checklist (vaga_id, item, concluido) VALUES (%s, %s, %s)',
                    [(vid, i, int(bool(ok))) for i, ok in enumerate(v['checklist'])])
    cur.execute('DELETE FROM vaga_aprovacoes WHERE vaga_id = %s', (vid,))
    if v['aprovacoes']:
        cur.executemany('INSERT INTO vaga_aprovacoes (vaga_id, ordem, papel, pessoa, aprovado, data_aprovacao) '
                        'VALUES (%s, %s, %s, %s, %s, %s)',
                        [(vid, i, a['papel'], a['pessoa'], int(bool(a['ok'])), a['data'])
                         for i, a in enumerate(v['aprovacoes'])])


def salvar_vaga(v):
    """Grava a vaga com checklist e aprovações. Atualiza v['id'] e v['versao'] só após o commit."""
    def f(cur):
        vid, ver = _upsert(cur, 'vagas', _COLS_VAGA, _valores_vaga(v), v)
        _filhos_vaga(cur, vid, v)
        return vid, ver
    v['id'], v['versao'] = _transacao(f)
    return v['id']


def salvar_candidato(c):
    c['id'], c['versao'] = _transacao(lambda cur: _upsert(cur, 'candidatos', _COLS_CAND, _valores_cand(c), c))
    return c['id']


def salvar_entrevista(e):
    """Grava a entrevista e, se informada, a lista de entrevistadores (mesma transação)."""
    def f(cur):
        eid, ver = _upsert(cur, 'entrevistas', _COLS_ENT, _valores_ent(e), e)
        if 'entrevistadores' in e:
            cur.execute('DELETE FROM entrevista_entrevistadores WHERE entrevista_id = %s', (eid,))
            ids = list(dict.fromkeys(e['entrevistadores']))
            if ids:
                cur.executemany('INSERT INTO entrevista_entrevistadores (entrevista_id, usuario_id) VALUES (%s, %s)',
                                [(eid, u) for u in ids])
        return eid, ver
    e['id'], e['versao'] = _transacao(f)
    return e['id']
def encerrar_candidato(c, entrevistas_cancelar):
    """Grava o novo status do candidato e exclui as entrevistas informadas, na mesma transação."""
    def f(cur):
        r = _upsert(cur, 'candidatos', _COLS_CAND, _valores_cand(c), c)
        for e in entrevistas_cancelar:
            cur.execute('DELETE FROM entrevistas WHERE id = %s', (e['id'],))
        return r
    c['id'], c['versao'] = _transacao(f)


def excluir_candidato(c):
    """Remove o candidato e as entrevistas dele."""
    def f(cur):
        cur.execute('DELETE FROM entrevistas WHERE candidato_id = %s', (c['id'],))
        cur.execute('DELETE FROM candidatos WHERE id = %s AND versao = %s', (c['id'], c.get('versao', 1)))
        if cur.rowcount != 1:
            raise Conflito('candidatos')
    _transacao(f)


def excluir_entrevista(e):
    def f(cur):
        cur.execute('DELETE FROM entrevistas WHERE id = %s AND versao = %s', (e['id'], e.get('versao', 1)))
        if cur.rowcount != 1:
            raise Conflito('entrevistas')
    _transacao(f)


def renomear_usuario_nas_vagas(usuario_id, novo_nome):
    """Atualiza o nome gravado nas vagas em que o usuário é responsável ou solicitante."""
    def f(cur):
        cur.execute('UPDATE vagas SET responsavel = %s, versao = versao + 1 WHERE responsavel_id = %s', (novo_nome, usuario_id))
        cur.execute('UPDATE vagas SET solicitante = %s, versao = versao + 1 WHERE solicitante_id = %s', (novo_nome, usuario_id))
    _transacao(f)


def inserir_historico(h):
    h['db_id'] = _transacao(lambda cur: (cur.execute(
        'INSERT INTO historico (quando, vaga_id, texto) VALUES (%s, %s, %s)',
        (h['quando'], h['vaga_id'], h['txt'][:500])), cur.lastrowid)[1])


def carga_inicial(VAGAS, CANDIDATOS, ENTREVISTAS, PESSOAS=()):
    """Usado só pelo --exemplo (banco vazio): grava tudo e usa os ids gerados pelo MySQL."""
    def f(cur):
        ids_vaga, ids_cand, ids_pes = {}, {}, {}
        for p in PESSOAS:
            antigo, p['id'] = p['id'], None
            p['id'], p['versao'] = _upsert(cur, 'pessoas', _COLS_PES, _valores_pes(p), p)
            ids_pes[antigo] = p['id']
        for v in VAGAS:
            antigo, v['id'] = v['id'], None
            v['id'], v['versao'] = _upsert(cur, 'vagas', _COLS_VAGA, _valores_vaga(v), v)
            _filhos_vaga(cur, v['id'], v)
            ids_vaga[antigo] = v['id']
        for c in CANDIDATOS:
            antigo, c['id'] = c['id'], None
            c['vaga_id'] = ids_vaga[c['vaga_id']]
            c['pessoa_id'] = ids_pes.get(c.get('pessoa_id'))
            c['id'], c['versao'] = _upsert(cur, 'candidatos', _COLS_CAND, _valores_cand(c), c)
            ids_cand[antigo] = c['id']
        for e in ENTREVISTAS:
            e['id'] = None
            e['cand_id'] = ids_cand[e['cand_id']]
            e['id'], e['versao'] = _upsert(cur, 'entrevistas', _COLS_ENT, _valores_ent(e), e)
    _transacao(f)


# ---------------------------------------------------------------------
# Departamentos e parâmetros (v0.12)
# ---------------------------------------------------------------------
def carregar_departamentos(DEPTOS):
    DEPTOS[:] = [dict(codigo=r[0], nome=r[1] or r[0], diretor=r[2] or '', email_diretor=r[3] or '',
                      md=r[4] or '', email_md=r[5] or '', ativo=bool(r[6]))
                 for r in _consulta('SELECT codigo, nome, diretor, email_diretor, md, email_md, ativo '
                                    'FROM departamentos ORDER BY codigo')]


def salvar_departamento(d, novo=False):
    v = (d['nome'], d['diretor'] or None, d['email_diretor'] or None, d['md'] or None, d['email_md'] or None, int(d['ativo']))
    if novo:
        _transacao(lambda cur: cur.execute(
            'INSERT INTO departamentos (nome, diretor, email_diretor, md, email_md, ativo, codigo) '
            'VALUES (%s, %s, %s, %s, %s, %s, %s)', v + (d['codigo'],)))
    else:
        _transacao(lambda cur: cur.execute(
            'UPDATE departamentos SET nome = %s, diretor = %s, email_diretor = %s, md = %s, email_md = %s, ativo = %s '
            'WHERE codigo = %s', v + (d['codigo'],)))


def excluir_departamento(codigo):
    _transacao(lambda cur: cur.execute('DELETE FROM departamentos WHERE codigo = %s', (codigo,)))


def carregar_parametros(PARAM):
    PARAM.clear()
    PARAM.update({k: v for k, v in _consulta('SELECT chave, valor FROM parametros')})


def salvar_parametros(valores):
    def f(cur):
        for k, v in valores.items():
            cur.execute('UPDATE parametros SET valor = %s WHERE chave = %s', (v, k))
            if cur.rowcount == 0:
                cur.execute('SELECT 1 FROM parametros WHERE chave = %s', (k,))
                if not cur.fetchall():
                    cur.execute('INSERT INTO parametros (chave, valor) VALUES (%s, %s)', (k, v))
    _transacao(f)


# ---------------------------------------------------------------------
# Cadastros administrativos: usuários, cargos, perfis e permissões
# ---------------------------------------------------------------------
ITERACOES = 240_000


def gerar_hash(senha):
    sal = secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac('sha256', senha.encode('utf-8'), bytes.fromhex(sal), ITERACOES).hex()
    return f'pbkdf2_sha256${ITERACOES}${sal}${h}'


def conferir_senha(senha, guardado):
    try:
        alg, it, sal, h = (guardado or '').split('$')
        calc = hashlib.pbkdf2_hmac('sha256', senha.encode('utf-8'), bytes.fromhex(sal), int(it)).hex()
        return alg == 'pbkdf2_sha256' and hmac.compare_digest(calc, h)
    except (ValueError, TypeError):
        return False


def _executar(*comandos):
    """Executa (sql, params) em uma transação. Retorna o lastrowid do último comando."""
    def f(cur):
        for sql, params in comandos:
            if isinstance(params, list):
                if params:
                    cur.executemany(sql, params)
            else:
                cur.execute(sql, params)
        return cur.lastrowid
    return _transacao(f)


def carregar_acesso(PERFIS, PERMISSOES, MATRIZ):
    PERFIS[:] = [dict(codigo=r[0], nome=r[1], descricao=r[2] or '', escopo=r[3])
                 for r in _consulta('SELECT codigo, nome, descricao, escopo FROM perfis ORDER BY ordem, nome')]
    PERMISSOES[:] = [dict(codigo=r[0], descricao=r[1], grupo=r[2])
                     for r in _consulta('SELECT codigo, descricao, grupo FROM permissoes ORDER BY ordem, codigo')]
    MATRIZ.clear()
    for p in PERFIS:
        MATRIZ[p['codigo']] = {}
    for perfil, perm, alcance in _consulta('SELECT perfil_codigo, permissao_codigo, alcance FROM perfil_permissoes'):
        MATRIZ.setdefault(perfil, {})[perm] = alcance


def salvar_permissoes_perfil(perfil, permissoes):
    """permissoes: dict {codigo: 'total'|'restrito'} (ausente = sem permissão)."""
    _executar(('DELETE FROM perfil_permissoes WHERE perfil_codigo = %s', (perfil,)),
              ('INSERT INTO perfil_permissoes (perfil_codigo, permissao_codigo, alcance) VALUES (%s, %s, %s)',
               [(perfil, k, a) for k, a in permissoes.items()]))


def carregar_cadastros(USUARIOS, CARGOS):
    CARGOS[:] = [dict(id=r[0], nome=r[1], descricao=r[2] or '', ativo=bool(r[3]), perfil_padrao=r[4])
                 for r in _consulta('SELECT id, nome, descricao, ativo, perfil_padrao FROM cargos ORDER BY nome')]
    USUARIOS[:] = [dict(id=r[0], nome=r[1], email=r[2], cargo_id=r[3], departamento=r[4], perfil=r[5],
                        ativo=bool(r[6]), tem_senha=bool(r[7]), trocar_senha=bool(r[8]), ultimo_acesso=r[9])
                   for r in _consulta('SELECT id, nome, email, cargo_id, departamento, perfil_codigo, ativo, '
                                      'senha_hash IS NOT NULL, trocar_senha, ultimo_acesso FROM usuarios ORDER BY nome')]


def salvar_cargo(c):
    """Insere (sem id) ou atualiza (com id). Retorna o id."""
    v = (c['nome'], c['descricao'], c.get('perfil_padrao'), int(c['ativo']))
    if c.get('id'):
        _executar(('UPDATE cargos SET nome = %s, descricao = %s, perfil_padrao = %s, ativo = %s WHERE id = %s', v + (c['id'],)))
        return c['id']
    return _executar(('INSERT INTO cargos (nome, descricao, perfil_padrao, ativo) VALUES (%s, %s, %s, %s)', v))


def salvar_usuario(u, senha=None, trocar_senha=None):
    """Insere/atualiza dados do usuário. A senha só é alterada se informada."""
    v = (u['nome'], u['email'], u['cargo_id'], u['departamento'], u['perfil'], int(u['ativo']))
    if u.get('id'):
        cmds = [('UPDATE usuarios SET nome = %s, email = %s, cargo_id = %s, departamento = %s, perfil_codigo = %s, '
                 'ativo = %s WHERE id = %s', v + (u['id'],))]
        if senha:
            cmds.append(('UPDATE usuarios SET senha_hash = %s, trocar_senha = %s WHERE id = %s',
                         (gerar_hash(senha), int(bool(trocar_senha)), u['id'])))
        _executar(*cmds)
        return u['id']
    return _executar(('INSERT INTO usuarios (nome, email, cargo_id, departamento, perfil_codigo, ativo, senha_hash, trocar_senha) '
                      'VALUES (%s, %s, %s, %s, %s, %s, %s, %s)',
                      v + (gerar_hash(senha) if senha else None, int(bool(trocar_senha)))))


def definir_senha(usuario_id, senha, trocar_senha=False):
    _executar(('UPDATE usuarios SET senha_hash = %s, trocar_senha = %s WHERE id = %s',
               (gerar_hash(senha), int(trocar_senha), usuario_id)))


def autenticar(email, senha):
    """Retorna o id do usuário se e-mail/senha conferem e o usuário está ativo; senão None."""
    linhas = _consulta('SELECT id, senha_hash, ativo FROM usuarios WHERE email = %s', (email,))
    if not linhas:
        conferir_senha(senha, gerar_hash('x'))  # tempo semelhante para e-mail inexistente
        return None
    uid, h, ativo = linhas[0]
    if not ativo or not h or not conferir_senha(senha, h):
        return None
    _executar(('UPDATE usuarios SET ultimo_acesso = %s WHERE id = %s', (datetime.now().replace(microsecond=0), uid)))
    return uid


def existe_login():
    return bool(_consulta('SELECT 1 FROM usuarios WHERE senha_hash IS NOT NULL AND ativo = 1 LIMIT 1'))


def excluir_cargo(cargo_id):
    _executar(('DELETE FROM cargos WHERE id = %s', (cargo_id,)))


def excluir_usuario(usuario_id):
    _executar(('DELETE FROM usuarios WHERE id = %s', (usuario_id,)))


def mensagem_erro(erro):
    """Traduz erros comuns do MySQL para o usuário."""
    txt = str(erro)
    if 'Duplicate entry' in txt or 'UNIQUE' in txt:
        return 'Já existe um registro com esse valor (código, nome do cargo ou e-mail do usuário).'
    if 'foreign key' in txt.lower():
        return 'Registro em uso por outro cadastro; desative em vez de excluir.'
    if 'command denied' in txt.lower():
        return 'O usuário do MySQL do app não tem permissão para esta operação (veja os GRANTs).'
    return txt



# ---------------------------------------------------------------------
# Cadastro único de candidatos (v0.15): pessoas e observações
# ---------------------------------------------------------------------
_COLS_PES = ('nome', 'email', 'telefone', 'linkedin', 'competencias', 'resumo', 'criado_em',
             'indicado', 'indicacao_nome', 'indicacao_email', 'indicacao_depto', 'indicacao_notas')  # v0.30: indicação
_SQL_PES = ('SELECT id, nome, email, telefone, linkedin, competencias, resumo, criado_em, versao, '
            'indicado, indicacao_nome, indicacao_email, indicacao_depto, indicacao_notas FROM pessoas')


def _valores_pes(p):
    return (p['nome'], (p.get('email') or '').strip().lower() or None, p.get('telefone') or None,
            p.get('linkedin') or None, ';'.join(p.get('tags') or [])[:500], p.get('resumo') or None, p.get('criado_em'),
            *_valores_indicacao(p))


def _valores_indicacao(p):
    """v0.30: indicação de colaborador MCB. Se não indicado, grava os campos vazios."""
    if not p.get('indicado'):
        return (0, None, None, None, None)
    return (1, (p.get('indicacao_nome') or '').strip()[:120] or None,
            (p.get('indicacao_email') or '').strip().lower()[:160] or None,
            (p.get('indicacao_depto') or '')[:50] or None, (p.get('indicacao_notas') or '').strip()[:2000] or None)


def _ler_pes(cur, where='', params=()):
    cur.execute(_SQL_PES + where, params)
    return [dict(id=r[0], nome=r[1], email=r[2] or '', telefone=r[3] or '', linkedin=r[4] or '',
                 tags=[t for t in (r[5] or '').split(';') if t], resumo=r[6] or '', criado_em=r[7], versao=r[8],
                 indicado=bool(r[9]), indicacao_nome=r[10] or '', indicacao_email=r[11] or '',
                 indicacao_depto=r[12] or '', indicacao_notas=r[13] or '')
            for r in cur.fetchall()]


def carregar_pessoas(PESSOAS, OBS):
    con = CONECTAR()
    try:
        cur = con.cursor()
        PESSOAS[:] = _ler_pes(cur, ' WHERE anonimizado_em IS NULL ORDER BY nome')
        cur.execute('SELECT id, pessoa_id, candidato_id, quando, autor, texto FROM observacoes ORDER BY quando DESC, id DESC')
        OBS[:] = [dict(id=r[0], pessoa_id=r[1], cand_id=r[2], quando=r[3], autor=r[4] or '', texto=r[5] or '')
                  for r in cur.fetchall()]
    finally:
        con.close()


def ler_pessoa(pid):
    con = CONECTAR()
    try:
        r = _ler_pes(con.cursor(), ' WHERE id = %s AND anonimizado_em IS NULL', (pid,))
        return r[0] if r else None
    finally:
        con.close()


def salvar_pessoa(p):
    """Grava a pessoa e copia nome, e-mail e competências para as candidaturas dela (mesma transação)."""
    def f(cur):
        pid, ver = _upsert(cur, 'pessoas', _COLS_PES, _valores_pes(p), p)
        cur.execute('UPDATE candidatos SET nome = %s, email = %s, competencias = %s, versao = versao + 1 '
                    'WHERE pessoa_id = %s',
                    (p['nome'], (p.get('email') or '').strip().lower(), ';'.join(p.get('tags') or [])[:500], pid))
        return pid, ver
    p['id'], p['versao'] = _transacao(f)
    return p['id']


def nova_candidatura(p, c):
    """Cria a pessoa (se ainda não tem id) e a candidatura, na mesma transação."""
    def f(cur):
        if p.get('id'):
            pid, pver = p['id'], p.get('versao', 1)
        else:
            pid, pver = _upsert(cur, 'pessoas', _COLS_PES, _valores_pes(p), p)
        c['pessoa_id'] = pid
        cid, cver = _upsert(cur, 'candidatos', _COLS_CAND, _valores_cand(c), c)
        return pid, pver, cid, cver
    p['id'], p['versao'], c['id'], c['versao'] = _transacao(f)


def excluir_pessoa(p):
    """Exclui o cadastro (só se não houver candidaturas). Observações saem junto; os arquivos entram na fila de exclusão."""
    def f(cur):
        cur.execute('SELECT COUNT(*) FROM candidatos WHERE pessoa_id = %s', (p['id'],))
        if cur.fetchall()[0][0]:
            raise ValueError('Esta pessoa ainda tem candidaturas. Exclua as candidaturas antes.')
        cur.execute('DELETE FROM observacoes WHERE pessoa_id = %s', (p['id'],))
        cur.execute('SELECT arquivo FROM anexos WHERE pessoa_id = %s', (p['id'],))
        _enfileirar_arquivos(cur, [r[0] for r in cur.fetchall()], None)
        cur.execute('DELETE FROM anexos WHERE pessoa_id = %s', (p['id'],))
        cur.execute('DELETE FROM pessoas WHERE id = %s AND versao = %s', (p['id'], p.get('versao', 1)))
        if cur.rowcount != 1:
            raise Conflito('pessoas')
    _transacao(f)


def inserir_observacao(o):
    o['id'] = _transacao(lambda cur: (cur.execute(
        'INSERT INTO observacoes (pessoa_id, candidato_id, quando, autor, texto) VALUES (%s, %s, %s, %s, %s)',
        (o['pessoa_id'], o.get('cand_id'), o['quando'], (o.get('autor') or '')[:120], o['texto'])), cur.lastrowid)[1])


def excluir_observacao(oid):
    _transacao(lambda cur: cur.execute('DELETE FROM observacoes WHERE id = %s', (oid,)))



# ---------------------------------------------------------------------
# Currículos e anexos (v0.16) — o arquivo fica em disco; aqui só os metadados
# ---------------------------------------------------------------------
def carregar_anexos(ANEXOS):
    ANEXOS[:] = [dict(id=r[0], pessoa_id=r[1], tipo=r[2], nome=r[3], arquivo=r[4], tamanho=r[5], quando=r[6], autor=r[7] or '')
                 for r in _consulta('SELECT id, pessoa_id, tipo, nome_original, arquivo, tamanho, enviado_em, enviado_por '
                                    'FROM anexos ORDER BY enviado_em DESC, id DESC')]


def inserir_anexo(a):
    a['id'] = _transacao(lambda cur: (cur.execute(
        'INSERT INTO anexos (pessoa_id, tipo, nome_original, arquivo, tamanho, enviado_em, enviado_por) '
        'VALUES (%s, %s, %s, %s, %s, %s, %s)',
        (a['pessoa_id'], a['tipo'], a['nome'][:255], a['arquivo'], a['tamanho'], a['quando'], (a.get('autor') or '')[:120])),
        cur.lastrowid)[1])


def excluir_anexo(aid):
    """Remove o registro e coloca o arquivo na fila de exclusão física (na mesma transação)."""
    def f(cur):
        cur.execute('SELECT arquivo FROM anexos WHERE id = %s', (aid,))
        linhas = cur.fetchall()
        if linhas:
            _enfileirar_arquivos(cur, [linhas[0][0]], None)
        cur.execute('DELETE FROM anexos WHERE id = %s', (aid,))
        return linhas[0][0] if linhas else ''
    return _transacao(f)



# ---------------------------------------------------------------------
# Pareceres de entrevista e fila de integração Teams/Bookings (v0.18)
# ---------------------------------------------------------------------
def carregar_pareceres(PARECERES):
    PARECERES[:] = [dict(entrevista_id=r[0], usuario_id=r[1], autor=r[2] or '', nota=r[3], rec=r[4],
                         fortes=r[5] or '', atencao=r[6] or '', quando=r[7])
                    for r in _consulta('SELECT entrevista_id, usuario_id, autor, nota, recomendacao, pontos_fortes, '
                                       'pontos_atencao, quando FROM entrevista_pareceres ORDER BY quando DESC')]


def salvar_parecer(p):
    """Um parecer por entrevistador e entrevista: grava ou substitui."""
    _transacao(lambda cur: cur.execute(
        'INSERT INTO entrevista_pareceres (entrevista_id, usuario_id, autor, nota, recomendacao, pontos_fortes, '
        'pontos_atencao, quando) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) '
        'ON DUPLICATE KEY UPDATE autor = VALUES(autor), nota = VALUES(nota), recomendacao = VALUES(recomendacao), '
        'pontos_fortes = VALUES(pontos_fortes), pontos_atencao = VALUES(pontos_atencao), quando = VALUES(quando)',
        (p['entrevista_id'], p['usuario_id'], (p.get('autor') or '')[:120], int(p['nota']), p['rec'],
         p.get('fortes') or None, p.get('atencao') or None, p['quando'])))


def enfileirar_integracao(entrevista_id, acao, provedor, ext_evento_id=''):
    _transacao(lambda cur: cur.execute(
        'INSERT INTO integracao_fila (entrevista_id, acao, provedor, ext_evento_id, status, criado_em) '
        "VALUES (%s, %s, %s, %s, 'pendente', %s)",
        (entrevista_id, acao, provedor, ext_evento_id or None, datetime.now().replace(microsecond=0))))


def pendentes_integracao(limite=20):
    return [dict(id=r[0], entrevista_id=r[1], acao=r[2], provedor=r[3], ext_evento_id=r[4] or '', tentativas=r[5])
            for r in _consulta("SELECT id, entrevista_id, acao, provedor, ext_evento_id, tentativas FROM integracao_fila "
                               "WHERE status IN ('pendente', 'erro') AND tentativas < 5 ORDER BY id LIMIT %s", (limite,))]


def marcar_integracao(fila_id, status, erro=''):
    _transacao(lambda cur: cur.execute(
        'UPDATE integracao_fila SET status = %s, erro = %s, tentativas = tentativas + 1, processado_em = %s WHERE id = %s',
        (status, (erro or '')[:1000] or None, datetime.now().replace(microsecond=0), fila_id)))


def gravar_ext_entrevista(entrevista_id, provedor, evento_id, link, status):
    _transacao(lambda cur: cur.execute(
        "UPDATE entrevistas SET ext_provedor = %s, ext_evento_id = %s, link_teams = COALESCE(NULLIF(%s, ''), link_teams), "
        'ext_status = %s, ext_sincronizado_em = %s, versao = versao + 1 WHERE id = %s',
        (provedor, evento_id or None, link or '', status, datetime.now().replace(microsecond=0), entrevista_id)))


def resumo_integracao():
    return {s: n for s, n in _consulta('SELECT status, COUNT(*) FROM integracao_fila GROUP BY status')}



# ---------------------------------------------------------------------
# Propostas e observações da vaga (v0.19)
# ---------------------------------------------------------------------
def carregar_propostas(PROPOSTAS):
    PROPOSTAS.clear()
    for r in _consulta('SELECT candidato_id, salario, data_inicio, status, observacao, autor, atualizado_em FROM propostas'):
        PROPOSTAS[r[0]] = dict(cand_id=r[0], salario=float(r[1]) if r[1] is not None else None, inicio=r[2],
                               status=r[3], obs=r[4] or '', autor=r[5] or '', quando=r[6])


def salvar_proposta(p):
    _transacao(lambda cur: cur.execute(
        'INSERT INTO propostas (candidato_id, salario, data_inicio, status, observacao, autor, atualizado_em) '
        'VALUES (%s, %s, %s, %s, %s, %s, %s) ON DUPLICATE KEY UPDATE salario = VALUES(salario), '
        'data_inicio = VALUES(data_inicio), status = VALUES(status), observacao = VALUES(observacao), '
        'autor = VALUES(autor), atualizado_em = VALUES(atualizado_em)',
        (p['cand_id'], p.get('salario'), p.get('inicio'), p['status'], (p.get('obs') or '')[:500] or None,
         (p.get('autor') or '')[:120] or None, p['quando'])))


def carregar_obs_vaga(OBS_VAGA):
    OBS_VAGA[:] = [dict(id=r[0], vaga_id=r[1], autor=r[2] or '', texto=r[3], quando=r[4])
                   for r in _consulta('SELECT id, vaga_id, autor, texto, quando FROM vaga_observacoes ORDER BY quando DESC, id DESC')]


def inserir_obs_vaga(o):
    def f(cur):
        cur.execute('INSERT INTO vaga_observacoes (vaga_id, autor, texto, quando) VALUES (%s, %s, %s, %s)',
                    (o['vaga_id'], (o.get('autor') or '')[:120] or None, o['texto'], o['quando']))
        return cur.lastrowid
    o['id'] = _transacao(f)
    return o['id']


def excluir_obs_vaga(oid):
    _transacao(lambda cur: cur.execute('DELETE FROM vaga_observacoes WHERE id = %s', (oid,)))



# ---------------------------------------------------------------------
# Histórico com filtros (v0.21)
# ---------------------------------------------------------------------
def consultar_historico(inicio, fim, vaga_ids=None, termo='', autor='', limite=5000):
    """inicio/fim: datas (fim inclusivo). vaga_ids: None = todas; conjunto = só essas (e sem vaga, se 0 estiver nele)."""
    sql = 'SELECT id, quando, vaga_id, texto FROM historico WHERE quando >= %s AND quando < %s'
    params = [inicio, fim + timedelta(days=1)]
    if vaga_ids is not None:
        ids = [i for i in vaga_ids if i]
        partes = []
        if ids:
            partes.append('vaga_id IN (' + ', '.join(['%s'] * len(ids)) + ')')
            params += ids
        if 0 in vaga_ids:
            partes.append('vaga_id IS NULL')
        if not partes:
            return []
        sql += ' AND (' + ' OR '.join(partes) + ')'
    if termo:
        sql += ' AND texto LIKE %s'
        params.append(f'%{termo}%')
    if autor:
        sql += ' AND texto LIKE %s'
        params.append(f'%— por {autor}%')
    sql += ' ORDER BY quando DESC, id DESC LIMIT %s'
    params.append(int(limite))
    return [dict(db_id=r[0], quando=r[1], vaga_id=r[2], txt=r[3]) for r in _consulta(sql, tuple(params))]



# ---------------------------------------------------------------------
# Registro de acessos (v0.22)
# ---------------------------------------------------------------------
def registrar_acesso(evento, usuario_id=None, email='', detalhe='', ip=''):
    _transacao(lambda cur: cur.execute(
        'INSERT INTO acessos (quando, usuario_id, email, evento, detalhe, ip) VALUES (%s, %s, %s, %s, %s, %s)',
        (datetime.now().replace(microsecond=0), usuario_id, (email or '')[:160] or None, evento[:30],
         (detalhe or '')[:500] or None, (ip or '')[:64] or None)))


def consultar_acessos(inicio, fim, evento='', termo='', limite=5000):
    sql = 'SELECT quando, usuario_id, email, evento, detalhe, ip FROM acessos WHERE quando >= %s AND quando < %s'
    params = [inicio, fim + timedelta(days=1)]
    if evento:
        sql += ' AND evento = %s'
        params.append(evento)
    if termo:
        sql += ' AND (email LIKE %s OR detalhe LIKE %s)'
        params += [f'%{termo}%', f'%{termo}%']
    sql += ' ORDER BY quando DESC, id DESC LIMIT %s'
    params.append(int(limite))
    return [dict(quando=r[0], usuario_id=r[1], email=r[2] or '', evento=r[3], detalhe=r[4] or '', ip=r[5] or '')
            for r in _consulta(sql, tuple(params))]



# ---------------------------------------------------------------------
# LGPD (v0.24): retenção, exclusão a pedido, anonimização e fila de exclusão de arquivos
# ---------------------------------------------------------------------
RETENCAO_PADRAO_MESES = 48
TXT_REMOVIDO = '[candidato removido]'
TXT_ANONIMIZADO = '[candidato anonimizado]'


def validar_retencao_meses(valor):
    try:
        meses = int(str(valor).strip())
    except (ValueError, TypeError):
        raise ValueError('Informe um número inteiro de 1 a 120 meses.') from None
    if not 1 <= meses <= 120:
        raise ValueError('Informe um número inteiro de 1 a 120 meses.')
    return meses


def retencao_meses():
    linhas = _consulta('SELECT valor FROM parametros WHERE chave = %s', ('rh_retencao_meses',))
    return validar_retencao_meses(linhas[0][0]) if linhas else RETENCAO_PADRAO_MESES


def salvar_retencao_meses(valor):
    meses = validar_retencao_meses(valor)
    salvar_parametros({'rh_retencao_meses': str(meses)})
    return meses


def _subtrair_meses(d, meses):
    idx = d.year * 12 + (d.month - 1) - meses
    ano, mes = divmod(idx, 12)
    mes += 1
    return date(ano, mes, min(d.day, calendar.monthrange(ano, mes)[1]))


def _in(ids):
    return '(' + ', '.join(['%s'] * len(ids)) + ')'


def ocultar_nomes(texto, nomes, substituto):
    """Troca nome/e-mail por um marcador, sem mexer em pedaços de outras palavras (ex.: 'Ana' em 'Analista')."""
    if not texto:
        return texto
    nomes = sorted({(x or '').strip() for x in nomes if x and len((x or '').strip()) >= 3}, key=len, reverse=True)
    for n in nomes:
        texto = re.sub(r'(?<!\w)' + re.escape(n) + r'(?!\w)', substituto, texto, flags=re.IGNORECASE)
    return texto


def _redigir_textos(cur, nomes, substituto):
    """Histórico e observações da vaga guardam nomes em texto livre: troca onde o nome/e-mail aparecer."""
    for tabela in ('historico', 'vaga_observacoes'):
        achados = {}
        for n in nomes:
            if not n or len(n.strip()) < 3:
                continue
            cur.execute(f'SELECT id, texto FROM {tabela} WHERE INSTR(texto, %s) > 0', (n.strip(),))
            for rid, texto in cur.fetchall():
                achados[rid] = texto
        for rid, texto in achados.items():
            novo = ocultar_nomes(texto, nomes, substituto)
            if novo != texto:
                cur.execute(f'UPDATE {tabela} SET texto = %s WHERE id = %s', (novo, rid))


def _enfileirar_arquivos(cur, arquivos, registro_id):
    for a in arquivos:
        cur.execute('INSERT INTO anexos_exclusao_pendente (arquivo, registro_id, criado_em, tentativas) VALUES (%s, %s, %s, 0)',
                    (a, registro_id, datetime.now().replace(microsecond=0)))


def _coletar_pessoa(cur, pid):
    cur.execute('SELECT id FROM candidatos WHERE pessoa_id = %s', (pid,))
    cids = [r[0] for r in cur.fetchall()]
    ents = []
    if cids:
        cur.execute(f'SELECT id, data, ext_provedor, ext_evento_id FROM entrevistas WHERE candidato_id IN {_in(cids)}', tuple(cids))
        ents = cur.fetchall()
    cur.execute('SELECT id, arquivo FROM anexos WHERE pessoa_id = %s', (pid,))
    return cids, ents, cur.fetchall()


def _contar(cur, sql, params):
    cur.execute(sql, params)
    return int(cur.fetchall()[0][0])


def _inserir_registro_lgpd(cur, tipo, pid, usuario_id, responsavel, data_pedido, canal, observacao, cont):
    cur.execute(
        'INSERT INTO lgpd_registros (quando, tipo, pessoa_ref, usuario_id, responsavel, data_pedido, canal, observacao, '
        'n_candidaturas, n_entrevistas, n_anexos, externos_cancelar, externos_revisar) '
        'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)',
        (datetime.now().replace(microsecond=0), tipo, pid, usuario_id, (responsavel or '')[:120] or None, data_pedido,
         (canal or '')[:40] or None, (observacao or '')[:500] or None, cont['candidaturas'], cont['entrevistas'],
         cont['anexos'], cont['externos_cancelar'], cont['externos_revisar']))
    return cur.lastrowid


def excluir_dados_pessoa(pid, versao, usuario_id, responsavel, data_pedido, canal, observacao, hoje):
    """Atende pedido de exclusão do titular: apaga a pessoa e tudo o que depende dela, numa única transação.

    Arquivos de anexo entram na fila de exclusão física (apagados do disco logo depois, com nova tentativa se falhar).
    Eventos futuros no Teams/Bookings entram na fila de cancelamento. Eventos passados ficam para revisão manual.
    """
    def f(cur):
        cur.execute('SELECT nome, email, versao FROM pessoas WHERE id = %s FOR UPDATE', (pid,))
        r = cur.fetchall()
        if not r:
            raise ValueError('Cadastro não encontrado (já foi removido?).')
        nome, email, ver = r[0]
        if ver != versao:
            raise Conflito('pessoas')
        cids, ents, anexos = _coletar_pessoa(cur, pid)
        eids = [e[0] for e in ents]
        cont = dict(candidaturas=len(cids), entrevistas=len(eids), anexos=len(anexos), externos_cancelar=0, externos_revisar=0)
        cancelar = []
        for _eid, data, prov, ext in ents:
            if ext:
                if data and data >= hoje:
                    cancelar.append((prov or 'teams', ext))
                else:
                    cont['externos_revisar'] += 1
        cont['externos_cancelar'] = len(cancelar)
        _redigir_textos(cur, [nome, email], TXT_REMOVIDO)
        if eids:
            cur.execute(f'DELETE FROM entrevista_pareceres WHERE entrevista_id IN {_in(eids)}', tuple(eids))
            cur.execute(f'DELETE FROM entrevista_entrevistadores WHERE entrevista_id IN {_in(eids)}', tuple(eids))
            cur.execute(f'DELETE FROM integracao_fila WHERE entrevista_id IN {_in(eids)}', tuple(eids))
            cur.execute(f'DELETE FROM entrevistas WHERE id IN {_in(eids)}', tuple(eids))
        cur.execute('DELETE FROM observacoes WHERE pessoa_id = %s', (pid,))
        if cids:
            cur.execute(f'DELETE FROM propostas WHERE candidato_id IN {_in(cids)}', tuple(cids))
        registro = _inserir_registro_lgpd(cur, 'exclusao', pid, usuario_id, responsavel, data_pedido, canal, observacao, cont)
        _enfileirar_arquivos(cur, [a[1] for a in anexos], registro)
        cur.execute('DELETE FROM anexos WHERE pessoa_id = %s', (pid,))
        cur.execute('DELETE FROM candidatos WHERE pessoa_id = %s', (pid,))
        cur.execute('DELETE FROM pessoas WHERE id = %s AND versao = %s', (pid, versao))
        if cur.rowcount != 1:
            raise Conflito('pessoas')
        agora = datetime.now().replace(microsecond=0)
        for prov, ext in cancelar:
            cur.execute("INSERT INTO integracao_fila (entrevista_id, acao, provedor, ext_evento_id, status, criado_em) "
                        "VALUES (%s, 'cancelar', %s, %s, 'pendente', %s)", (0, prov, ext, agora))
        return dict(registro=registro, **cont)
    return _transacao(f)


def _sql_elegiveis(por_id=False, limite=False):
    """Cadastro elegível: sem candidatura aberta ou contratada e parado desde antes da data de corte."""
    return ('SELECT p.id, p.nome, COUNT(c.id) AS n_cands, '
            'COALESCE(MAX(COALESCE(c.data_etapa, v.data_conclusao, v.data_etapa)), p.criado_em) AS referencia '
            'FROM pessoas p LEFT JOIN candidatos c ON c.pessoa_id = p.id LEFT JOIN vagas v ON v.id = c.vaga_id '
            'WHERE p.anonimizado_em IS NULL' + (' AND p.id = %s' if por_id else '') +
            ' GROUP BY p.id, p.nome, p.criado_em '
            'HAVING SUM(CASE WHEN c.id IS NULL THEN 0 WHEN c.etapa = %s THEN 1 '
            "WHEN c.status IN ('reprovado', 'desistente') OR v.situacao = 'cancelada' OR v.etapa = %s THEN 0 "
            'ELSE 1 END) = 0 '
            'AND COALESCE(MAX(COALESCE(c.data_etapa, v.data_conclusao, v.data_etapa)), p.criado_em) <= %s '
            'ORDER BY referencia, p.id' + (' LIMIT %s' if limite else ''))


def consultar_retencao(col_contratado, etapa_concluida, hoje, limite=50):
    """Cadastros para revisão humana. Retorna (meses, [(id, nome, n_candidaturas, data_referencia)])."""
    meses = retencao_meses()
    corte = _subtrair_meses(hoje, meses)
    linhas = _consulta(_sql_elegiveis(limite=True), (col_contratado, etapa_concluida, corte, max(1, min(int(limite), 200))))
    return meses, [(r[0], r[1], r[2], r[3]) for r in linhas]


def anonimizar_pessoa(pid, meses, col_contratado, etapa_concluida, hoje, usuario_id, responsavel, observacao=''):
    """Anonimiza um cadastro elegível. Reconfere a elegibilidade dentro da transação (a lista na tela pode estar velha)."""
    corte = _subtrair_meses(hoje, meses)

    def f(cur):
        cur.execute('SELECT nome, email FROM pessoas WHERE id = %s AND anonimizado_em IS NULL FOR UPDATE', (pid,))
        r = cur.fetchall()
        if not r:
            raise ValueError('Cadastro não encontrado ou já anonimizado.')
        nome, email = r[0]
        cur.execute(_sql_elegiveis(por_id=True), (pid, col_contratado, etapa_concluida, corte))
        if not cur.fetchall():
            raise ValueError('Este cadastro não atende mais aos critérios (houve movimentação recente ou candidatura em andamento).')
        pseudo = f'Candidato anonimizado #{pid}'
        cids, ents, anexos = _coletar_pessoa(cur, pid)
        eids = [e[0] for e in ents]
        cont = dict(candidaturas=len(cids), entrevistas=len(eids), anexos=len(anexos), externos_cancelar=0,
                    externos_revisar=sum(1 for e in ents if e[3]))
        _redigir_textos(cur, [nome, email], TXT_ANONIMIZADO)
        cur.execute('DELETE FROM observacoes WHERE pessoa_id = %s', (pid,))
        if eids:
            cur.execute(f'UPDATE entrevista_pareceres SET pontos_fortes = NULL, pontos_atencao = NULL '
                        f'WHERE entrevista_id IN {_in(eids)}', tuple(eids))
            cur.execute(f'UPDATE entrevistas SET link_teams = NULL, versao = versao + 1 WHERE id IN {_in(eids)}', tuple(eids))
        if cids:
            cur.execute(f'UPDATE propostas SET observacao = NULL WHERE candidato_id IN {_in(cids)}', tuple(cids))
            cur.execute("UPDATE candidatos SET nome = %s, email = '', competencias = NULL, motivo_saida = NULL, "
                        'versao = versao + 1 WHERE pessoa_id = %s', (pseudo, pid))
        registro = _inserir_registro_lgpd(cur, 'anonimizacao', pid, usuario_id, responsavel, None, 'Prazo de guarda', observacao, cont)
        _enfileirar_arquivos(cur, [a[1] for a in anexos], registro)
        cur.execute('DELETE FROM anexos WHERE pessoa_id = %s', (pid,))
        # v0.30: nome, e-mail e notas da indicação também são apagados (indicado e departamento ficam para estatística)
        cur.execute('UPDATE pessoas SET nome = %s, email = NULL, telefone = NULL, linkedin = NULL, competencias = NULL, '
                    'resumo = NULL, indicacao_nome = NULL, indicacao_email = NULL, indicacao_notas = NULL, anonimizado_em = %s, versao = versao + 1 WHERE id = %s',
                    (pseudo, datetime.now().replace(microsecond=0), pid))
        return dict(registro=registro, pseudonimo=pseudo, **cont)
    return _transacao(f)


def listar_arquivos_pendentes(limite=200):
    return [dict(id=r[0], arquivo=r[1], tentativas=r[2], erro=r[3] or '')
            for r in _consulta('SELECT id, arquivo, tentativas, ultimo_erro FROM anexos_exclusao_pendente ORDER BY id LIMIT %s',
                               (int(limite),))]


def resolver_pendente(pendente_id):
    _transacao(lambda cur: cur.execute('DELETE FROM anexos_exclusao_pendente WHERE id = %s', (pendente_id,)))


def falha_pendente(pendente_id, erro):
    _transacao(lambda cur: cur.execute(
        'UPDATE anexos_exclusao_pendente SET tentativas = tentativas + 1, ultimo_erro = %s WHERE id = %s',
        ((erro or '')[:300] or None, pendente_id)))


def contar_arquivos_pendentes():
    return int(_consulta('SELECT COUNT(*) FROM anexos_exclusao_pendente')[0][0])


def listar_registros_lgpd(limite=100):
    return [dict(id=r[0], quando=r[1], tipo=r[2], pessoa_ref=r[3], responsavel=r[4] or '', data_pedido=r[5], canal=r[6] or '',
                 observacao=r[7] or '', candidaturas=r[8], entrevistas=r[9], anexos=r[10], ext_cancelar=r[11], ext_revisar=r[12])
            for r in _consulta('SELECT id, quando, tipo, pessoa_ref, responsavel, data_pedido, canal, observacao, n_candidaturas, '
                               'n_entrevistas, n_anexos, externos_cancelar, externos_revisar '
                               'FROM lgpd_registros ORDER BY quando DESC, id DESC LIMIT %s', (int(limite),))]
 