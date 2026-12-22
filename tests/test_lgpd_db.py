"""Teste da camada de banco da v0.24 com SQLite (simulando o MySQL). Uso: python tests/test_lgpd_db.py
Não valida a sintaxe específica do MySQL (FOR UPDATE, INSTR etc. são adaptados) nem a interface."""
import os
import sqlite3
import sys
import types
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    import pymysql  # noqa: F401
except ImportError:
    sys.modules['pymysql'] = types.ModuleType('pymysql')
import db

ARQ = Path(__file__).with_name('lgpd_teste.sqlite')
if ARQ.exists():
    ARQ.unlink()
SCHEMA = '''
CREATE TABLE parametros(chave TEXT PRIMARY KEY, valor TEXT);
CREATE TABLE pessoas(id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, email TEXT, telefone TEXT, linkedin TEXT, competencias TEXT,
  resumo TEXT, criado_em DATE, versao INT NOT NULL DEFAULT 1, anonimizado_em DATETIME,
  indicado INT NOT NULL DEFAULT 0, indicacao_nome TEXT, indicacao_email TEXT, indicacao_depto TEXT, indicacao_notas TEXT);
CREATE TABLE vagas(id INTEGER PRIMARY KEY, etapa INT, situacao TEXT DEFAULT 'ativa', data_conclusao DATE, data_etapa DATE);
CREATE TABLE candidatos(id INTEGER PRIMARY KEY AUTOINCREMENT, pessoa_id INT, vaga_id INT, nome TEXT, email TEXT, etapa INT, data_etapa DATE,
  competencias TEXT, status TEXT DEFAULT 'ativo', motivo_saida TEXT, versao INT NOT NULL DEFAULT 1);
CREATE TABLE entrevistas(id INTEGER PRIMARY KEY AUTOINCREMENT, candidato_id INT, data DATE, link_teams TEXT, ext_provedor TEXT, ext_evento_id TEXT, versao INT DEFAULT 1);
CREATE TABLE entrevista_pareceres(id INTEGER PRIMARY KEY AUTOINCREMENT, entrevista_id INT, pontos_fortes TEXT, pontos_atencao TEXT, nota INT);
CREATE TABLE entrevista_entrevistadores(entrevista_id INT, usuario_id INT);
CREATE TABLE propostas(candidato_id INT, salario REAL, observacao TEXT);
CREATE TABLE observacoes(id INTEGER PRIMARY KEY AUTOINCREMENT, pessoa_id INT, candidato_id INT, texto TEXT);
CREATE TABLE vaga_observacoes(id INTEGER PRIMARY KEY AUTOINCREMENT, vaga_id INT, texto TEXT);
CREATE TABLE historico(id INTEGER PRIMARY KEY AUTOINCREMENT, quando TEXT, vaga_id INT, texto TEXT);
CREATE TABLE anexos(id INTEGER PRIMARY KEY AUTOINCREMENT, pessoa_id INT, arquivo TEXT);
CREATE TABLE integracao_fila(id INTEGER PRIMARY KEY AUTOINCREMENT, entrevista_id INT, acao TEXT, provedor TEXT, ext_evento_id TEXT, status TEXT, criado_em TEXT, erro TEXT);
CREATE TABLE lgpd_registros(id INTEGER PRIMARY KEY AUTOINCREMENT, quando TEXT, tipo TEXT, pessoa_ref INT, usuario_id INT, responsavel TEXT, data_pedido DATE,
  canal TEXT, observacao TEXT, n_candidaturas INT, n_entrevistas INT, n_anexos INT, externos_cancelar INT, externos_revisar INT);
CREATE TABLE anexos_exclusao_pendente(id INTEGER PRIMARY KEY AUTOINCREMENT, arquivo TEXT UNIQUE, registro_id INT, criado_em TEXT, tentativas INT, ultimo_erro TEXT);
'''
sqlite3.register_adapter(date, lambda d: d.isoformat())
sqlite3.register_adapter(datetime, lambda d: d.isoformat(sep=' '))
sqlite3.register_converter('DATE', lambda b: date.fromisoformat(b.decode()))
c0 = sqlite3.connect(ARQ)
c0.executescript(SCHEMA)
c0.commit()
c0.close()


class Cur:
    def __init__(s, c):
        s.c = c.cursor()

    def execute(s, sql, p=()):
        s.c.execute(sql.replace('%s', '?').replace(' FOR UPDATE', ''), p)

    def executemany(s, sql, p):
        s.c.executemany(sql.replace('%s', '?'), p)

    def fetchall(s):
        return s.c.fetchall()
    rowcount = property(lambda s: s.c.rowcount)
    lastrowid = property(lambda s: s.c.lastrowid)


class Con:
    def __init__(s):
        s.c = sqlite3.connect(ARQ, detect_types=sqlite3.PARSE_DECLTYPES)

    def cursor(s):
        return Cur(s.c)

    def commit(s):
        s.c.commit()

    def rollback(s):
        s.c.rollback()

    def close(s):
        s.c.close()


db.CONECTAR = Con
HOJE = date(2026, 12, 17)
ok_n = 0


def ok(cond, msg):
    global ok_n
    print(('OK   ' if cond else 'FALHOU ') + msg)
    if not cond:
        sys.exit(1)
    ok_n += 1


def sql(q, p=()):
    c = sqlite3.connect(ARQ, detect_types=sqlite3.PARSE_DECLTYPES)
    r = c.execute(q, p).fetchall()
    c.commit()
    c.close()
    return r


velho, recente = date(2022, 6, 1), date(2026, 11, 1)
sql("INSERT INTO vagas VALUES (1, 4, 'ativa', NULL, ?), (2, 6, 'ativa', ?, ?), (3, 4, 'cancelada', NULL, ?)", (recente, velho, velho, velho))
# 1 Ana Lima: reprovada em vaga velha -> elegível. 2 Bruno: reprovado recente -> não. 3 Carla: contratada -> nunca. 4 Diego: ativo em vaga aberta -> não.
# 5 Eva: só banco de talentos antigo -> elegível. 6 Fábio: vaga cancelada, status ativo, antigo -> elegível. 7 'Ana' homônima parcial.
for i, (n, e) in enumerate([('Ana Lima', 'ana@x.com'), ('Bruno Reis', 'bruno@x.com'), ('Carla Dias', 'carla@x.com'), ('Diego Paz', 'diego@x.com'),
                            ('Eva Nunes', 'eva@x.com'), ('Fábio Sá', 'fabio@x.com'), ('Ana', None)], 1):
    sql("INSERT INTO pessoas (id, nome, email, telefone, linkedin, competencias, resumo, criado_em) VALUES (?, ?, ?, '1199', 'in/x', 'Excel', 'resumo', ?)",
        (i, n, e, velho if n in ('Eva Nunes', 'Ana') else recente))
sql("INSERT INTO candidatos (id, pessoa_id, vaga_id, nome, email, etapa, data_etapa, status, motivo_saida) VALUES "
    "(1, 1, 2, 'Ana Lima', 'ana@x.com', 2, ?, 'reprovado', 'perfil'), (2, 2, 2, 'Bruno Reis', 'bruno@x.com', 1, ?, 'reprovado', 'x'),"
    "(3, 3, 2, 'Carla Dias', 'carla@x.com', 4, ?, 'ativo', NULL), (4, 4, 1, 'Diego Paz', 'diego@x.com', 1, ?, 'ativo', NULL),"
    "(6, 6, 3, 'Fábio Sá', 'fabio@x.com', 1, ?, 'ativo', NULL)", (velho, recente, velho, recente, velho))
sql("INSERT INTO entrevistas (id, candidato_id, data, link_teams, ext_provedor, ext_evento_id) VALUES (1, 1, ?, 'https://teams/x', 'teams', 'EV-PASSADO'),"
    "(2, 1, ?, NULL, 'teams', 'EV-FUTURO'), (3, 4, ?, NULL, NULL, NULL)", (velho, HOJE + timedelta(days=5), HOJE))
sql("INSERT INTO entrevista_pareceres (entrevista_id, pontos_fortes, pontos_atencao, nota) VALUES (1, 'Ana foi ótima', 'nenhum', 4)")
sql("INSERT INTO entrevista_entrevistadores VALUES (1, 9), (2, 9)")
sql("INSERT INTO propostas VALUES (1, 5000, 'ana pediu mais')")
sql("INSERT INTO observacoes (pessoa_id, candidato_id, texto) VALUES (1, 1, 'obs da Ana')")
sql("INSERT INTO vaga_observacoes (vaga_id, texto) VALUES (2, 'Falei com Ana Lima (ana@x.com) hoje'), (2, 'Analista sênior desejado')")
sql("INSERT INTO historico (quando, vaga_id, texto) VALUES ('2026-01-01', 2, 'Ana Lima: Triagem → Reprovado — por Admin'),"
    "('2026-01-02', 2, 'Analista Contábil: etapa nova'), ('2026-01-03', NULL, 'Candidato cadastrado: Ana Lima'), ('2026-01-04', 2, 'Bruno Reis: Inscritos')")
sql("INSERT INTO anexos (pessoa_id, arquivo) VALUES (1, '1_aaa.pdf'), (1, '1_bbb.pdf'), (2, '2_ccc.pdf')")
sql("INSERT INTO integracao_fila (entrevista_id, acao, provedor, ext_evento_id, status, criado_em, erro) VALUES (2, 'atualizar', 'teams', 'EV-FUTURO', 'pendente', '2026-12-01', 'erro com ana@x.com')")

# ---- prazo
ok(db.retencao_meses() == 48, 'prazo padrão = 48 meses (sem parâmetro gravado)')
db.salvar_retencao_meses(36)
ok(db.retencao_meses() == 36, 'prazo configurável e gravado')
for ruim in ('0', '121', 'abc', '', '1.5'):
    try:
        db.validar_retencao_meses(ruim)
        ok(False, f'prazo inválido aceito: {ruim!r}')
    except ValueError:
        pass
ok(True, 'prazos inválidos recusados (0, 121, texto, vazio, decimal)')
db.salvar_retencao_meses(48)
ok(db._subtrair_meses(date(2026, 3, 31), 1) == date(2026, 2, 28) and db._subtrair_meses(date(2026, 12, 17), 48) == date(2022, 12, 17),
   'subtração de meses respeita fim de mês')

# ---- elegibilidade
meses, lista = db.consultar_retencao(4, 6, HOJE)
ids = [x[0] for x in lista]
ok(set(ids) == {1, 5, 6, 7}, f'elegíveis: reprovada antiga, banco de talentos antigo, vaga cancelada, homônima antiga (obtido {ids})')
ok(2 not in ids and 3 not in ids and 4 not in ids, 'não entram: reprovado recente, contratada, candidatura ativa em vaga aberta')

# ---- anonimização
r = db.anonimizar_pessoa(1, 48, 4, 6, HOJE, 7, 'Admin', 'lote de teste')
ok(r['pseudonimo'] == 'Candidato anonimizado #1' and r['anexos'] == 2 and r['entrevistas'] == 2 and r['externos_revisar'] == 2, 'anonimizar retorna contagens')
p = sql('SELECT nome, email, telefone, linkedin, competencias, resumo, anonimizado_em FROM pessoas WHERE id = 1')[0]
ok(p[0] == 'Candidato anonimizado #1' and p[1] is None and p[2] is None and p[3] is None and p[4] is None and p[5] is None and p[6], 'pessoa: dados pessoais apagados e marcada')
c = sql('SELECT nome, email, competencias, motivo_saida, status, etapa, versao FROM candidatos WHERE id = 1')[0]
ok(c[0] == 'Candidato anonimizado #1' and c[1] == '' and c[2] is None and c[3] is None and c[4] == 'reprovado' and c[5] == 2 and c[6] == 2,
   'candidatura: identificação limpa, mas status, etapa e datas preservados (relatórios intactos)')
ok(sql('SELECT COUNT(*) FROM observacoes WHERE pessoa_id = 1')[0][0] == 0, 'observações do candidato apagadas')
ok(sql('SELECT COUNT(*) FROM anexos WHERE pessoa_id = 1')[0][0] == 0 and sql('SELECT COUNT(*) FROM anexos')[0][0] == 1, 'anexos removidos só dessa pessoa')
pend = [x[0] for x in sql('SELECT arquivo FROM anexos_exclusao_pendente ORDER BY id')]
ok(pend == ['1_aaa.pdf', '1_bbb.pdf'], 'arquivos na fila de exclusão física, na mesma transação')
pr = sql('SELECT pontos_fortes, pontos_atencao, nota FROM entrevista_pareceres')[0]
ok(pr == (None, None, 4), 'parecer: texto livre apagado, nota mantida')
ok(sql('SELECT link_teams FROM entrevistas WHERE id = 1')[0][0] is None and sql('SELECT salario, observacao FROM propostas')[0] == (5000.0, None),
   'link da reunião e observação da proposta limpos; salário mantido')
h = [x[0] for x in sql('SELECT texto FROM historico ORDER BY id')]
ok(h[0] == '[candidato anonimizado]: Triagem → Reprovado — por Admin' and h[1] == 'Analista Contábil: etapa nova' and h[2] == 'Candidato cadastrado: [candidato anonimizado]'
   and h[3] == 'Bruno Reis: Inscritos', 'histórico: nome trocado, "Analista" intacto, outras pessoas intactas')
vo = [x[0] for x in sql('SELECT texto FROM vaga_observacoes ORDER BY id')]
ok(vo == ['Falei com [candidato anonimizado] ([candidato anonimizado]) hoje', 'Analista sênior desejado'], 'observações da vaga: nome e e-mail trocados')
try:
    db.anonimizar_pessoa(1, 48, 4, 6, HOJE, 7, 'Admin')
    ok(False, 'anonimizou duas vezes')
except ValueError:
    ok(True, 'segunda anonimização recusada')
for pid_ruim, motivo in ((2, 'reprovado recente'), (3, 'contratada'), (4, 'candidatura ativa')):
    try:
        db.anonimizar_pessoa(pid_ruim, 48, 4, 6, HOJE, 7, 'Admin')
        ok(False, f'anonimizou indevidamente ({motivo})')
    except ValueError:
        pass
ok(sql("SELECT nome FROM pessoas WHERE id IN (2, 3, 4)") == [('Bruno Reis',), ('Carla Dias',), ('Diego Paz',)], 'inelegíveis recusadas no servidor e intactas')
ok(db.ler_pessoa(1) is None, 'ler_pessoa não devolve anonimizados')
reg = db.listar_registros_lgpd()[0]
ok(reg['tipo'] == 'anonimizacao' and reg['pessoa_ref'] == 1 and reg['responsavel'] == 'Admin' and 'Ana' not in str(reg), 'registro do atendimento sem dados pessoais')

# ---- exclusão a pedido
sql("INSERT INTO pessoas (id, nome, email, criado_em) VALUES (8, 'Gil Moura', 'gil@x.com', ?)", (recente,))
sql("INSERT INTO candidatos (id, pessoa_id, vaga_id, nome, email, etapa, data_etapa, status) VALUES (8, 8, 1, 'Gil Moura', 'gil@x.com', 1, ?, 'ativo')", (recente,))
sql("INSERT INTO entrevistas (id, candidato_id, data, ext_provedor, ext_evento_id) VALUES (8, 8, ?, 'teams', 'EV-GIL-FUT'), (9, 8, ?, 'teams', 'EV-GIL-PAS')",
    (HOJE + timedelta(days=2), recente))
sql("INSERT INTO entrevista_pareceres (entrevista_id, pontos_fortes, nota) VALUES (8, 'Gil bom', 5)")
sql("INSERT INTO entrevista_entrevistadores VALUES (8, 9)")
sql("INSERT INTO propostas VALUES (8, 7000, 'gil')")
sql("INSERT INTO observacoes (pessoa_id, candidato_id, texto) VALUES (8, 8, 'obs Gil')")
sql("INSERT INTO anexos (pessoa_id, arquivo) VALUES (8, '8_ddd.pdf')")
sql("INSERT INTO historico (quando, vaga_id, texto) VALUES ('2026-02-01', 1, 'Gil Moura adicionado (gil@x.com) — por Admin')")
sql("INSERT INTO integracao_fila (entrevista_id, acao, provedor, ext_evento_id, status, criado_em, erro) VALUES (8, 'criar', 'teams', NULL, 'erro', '2026-12-01', 'gil@x.com')")
try:
    db.excluir_dados_pessoa(8, 99, 7, 'Admin', HOJE, 'E-mail', '', HOJE)
    ok(False, 'exclusão com versão antiga aceita')
except db.Conflito:
    ok(sql('SELECT COUNT(*) FROM pessoas WHERE id = 8')[0][0] == 1, 'exclusão com versão antiga recusada, nada apagado')
r = db.excluir_dados_pessoa(8, 1, 7, 'Admin', HOJE, 'E-mail', 'pedido do titular', HOJE)
ok(r['candidaturas'] == 1 and r['entrevistas'] == 2 and r['anexos'] == 1 and r['externos_cancelar'] == 1 and r['externos_revisar'] == 1,
   'contagens: 1 evento futuro a cancelar, 1 passado para revisão manual')
for tabela, col, val in (('pessoas', 'id', 8), ('candidatos', 'pessoa_id', 8), ('entrevistas', 'candidato_id', 8), ('propostas', 'candidato_id', 8),
                         ('observacoes', 'pessoa_id', 8), ('anexos', 'pessoa_id', 8)):
    ok(sql(f'SELECT COUNT(*) FROM {tabela} WHERE {col} = ?', (val,))[0][0] == 0, f'{tabela}: dados do titular apagados')
ok(sql('SELECT COUNT(*) FROM entrevista_pareceres WHERE entrevista_id IN (8, 9)')[0][0] == 0 and sql('SELECT COUNT(*) FROM entrevista_entrevistadores WHERE entrevista_id = 8')[0][0] == 0,
   'pareceres e entrevistadores das entrevistas apagados')
ok('8_ddd.pdf' in [x[0] for x in sql('SELECT arquivo FROM anexos_exclusao_pendente')], 'arquivo do titular na fila de exclusão física')
fila = sql("SELECT acao, ext_evento_id FROM integracao_fila WHERE entrevista_id IN (0, 8, 9)")
ok(fila == [('cancelar', 'EV-GIL-FUT')], 'fila da agenda: pedidos antigos apagados (inclusive e-mail no erro); só o cancelamento do evento futuro')
ok(sql("SELECT texto FROM historico WHERE texto LIKE '%[candidato removido]%'")[0][0] == '[candidato removido] adicionado ([candidato removido]) — por Admin', 'histórico do titular redigido')
ok('Gil' not in ' '.join(x[0] for x in sql('SELECT texto FROM historico')), 'nenhuma menção ao titular restou no histórico')
ok(sql("SELECT COUNT(*) FROM pessoas WHERE id IN (2,3,4,5,6,7)")[0][0] == 6 and sql('SELECT COUNT(*) FROM candidatos')[0][0] == 5, 'dados de outras pessoas intactos')
reg = db.listar_registros_lgpd()[0]
ok(reg['tipo'] == 'exclusao' and reg['pessoa_ref'] == 8 and reg['canal'] == 'E-mail' and reg['data_pedido'] == HOJE and 'Gil' not in str(reg), 'registro mínimo do pedido (sem dados pessoais)')
try:
    db.excluir_dados_pessoa(8, 1, 7, 'Admin', HOJE, '', '', HOJE)
    ok(False, 'excluiu cadastro inexistente')
except ValueError:
    ok(True, 'excluir cadastro já removido é recusado')

# ---- atomicidade: falha no meio desfaz tudo
sql("INSERT INTO pessoas (id, nome, email, criado_em) VALUES (9, 'Hugo Teles', 'hugo@x.com', ?)", (recente,))
sql("INSERT INTO anexos (pessoa_id, arquivo) VALUES (9, '8_ddd.pdf')")  # nome repetido: a fila (UNIQUE) vai falhar
try:
    db.excluir_dados_pessoa(9, 1, 7, 'Admin', HOJE, '', '', HOJE)
    ok(False, 'falha esperada não ocorreu')
except Exception:
    ok(sql('SELECT COUNT(*) FROM pessoas WHERE id = 9')[0][0] == 1 and sql('SELECT COUNT(*) FROM anexos WHERE pessoa_id = 9')[0][0] == 1
       and sql("SELECT COUNT(*) FROM lgpd_registros WHERE pessoa_ref = 9")[0][0] == 0, 'erro no meio da exclusão: nada foi apagado (transação desfeita)')

# ---- fila de arquivos
pend = db.listar_arquivos_pendentes()
ok(len(pend) == 3 and db.contar_arquivos_pendentes() == 3, 'fila de arquivos pendentes listada')
db.falha_pendente(pend[0]['id'], 'PermissionError: x' * 50)
ok(db.listar_arquivos_pendentes()[0]['tentativas'] == 1 and len(db.listar_arquivos_pendentes()[0]['erro']) <= 300, 'falha registra tentativa e erro (limitado)')
db.resolver_pendente(pend[0]['id'])
ok(db.contar_arquivos_pendentes() == 2, 'arquivo apagado sai da fila')

# ---- exclusão simples e de anexo único também usam a fila
sql("INSERT INTO pessoas (id, nome, criado_em) VALUES (10, 'Iara', ?)", (recente,))
sql("INSERT INTO anexos (id, pessoa_id, arquivo) VALUES (50, 10, '10_eee.pdf')")
arq = db.excluir_anexo(50)
ok(arq == '10_eee.pdf' and '10_eee.pdf' in [x['arquivo'] for x in db.listar_arquivos_pendentes()] and sql('SELECT COUNT(*) FROM anexos WHERE id = 50')[0][0] == 0,
   'excluir anexo único: registro removido e arquivo na fila (não fica órfão)')
sql("INSERT INTO anexos (id, pessoa_id, arquivo) VALUES (51, 10, '10_fff.pdf')")
db.excluir_pessoa(dict(id=10, versao=1))
ok('10_fff.pdf' in [x['arquivo'] for x in db.listar_arquivos_pendentes()], 'excluir cadastro simples: arquivos na fila')

# ---- redação de nomes
ok(db.ocultar_nomes('Analista Ana e ana lima', ['Ana', 'Ana Lima'], 'X') == 'Analista X e X', 'redação: palavra inteira, sem quebrar "Analista"; nome maior primeiro')
ok(db.ocultar_nomes('Joao (a.b+c@x.com).', ['a.b+c@x.com'], 'X') == 'Joao (X).', 'redação de e-mail com caracteres especiais')
print(f'\nTODOS OS {ok_n} TESTES PASSARAM')
ARQ.unlink()
 