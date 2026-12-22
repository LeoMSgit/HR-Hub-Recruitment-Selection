"""Perfis de acesso, permissões por perfil, login (senha) e perfil padrão por cargo.

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None

OPT = dict(mysql_engine='InnoDB', mysql_charset='utf8mb4', mysql_collate='utf8mb4_unicode_ci')

PERFIS = [  # codigo, nome, descricao, escopo, ordem
    ('ADMIN', 'Administrador do sistema', 'Tudo, inclusive usuários, cargos e permissões', 'todas', 1),
    ('RH_GESTAO', 'RH – Gestão', 'Todo o processo, troca de responsável e aprovações', 'todas', 2),
    ('RH_RECRUTADOR', 'RH – Recrutador', 'Conduz as vagas pelas quais é responsável', 'todas', 3),
    ('RH_APOIO', 'RH – Apoio', 'Candidatos e entrevistas, sem avançar etapas', 'todas', 4),
    ('GESTOR', 'Gestor solicitante', 'Solicita vagas e acompanha as do seu departamento', 'departamento', 5),
    ('DIRETORIA', 'Diretoria (MD)', 'Acompanha as vagas do seu departamento', 'departamento', 6),
    ('CONSULTA', 'Consulta', 'Somente leitura e relatórios, sem dados pessoais', 'todas', 7),
]
PERMISSOES = [  # codigo, descricao, grupo, ordem
    ('vaga.criar', 'Criar solicitação de vaga', 'Vagas', 1),
    ('vaga.editar', 'Editar solicitação', 'Vagas', 2),
    ('vaga.checklist', 'Marcar checklist / validar (etapas 1–2)', 'Vagas', 3),
    ('vaga.etapa', 'Avançar ou voltar etapa da vaga', 'Vagas', 4),
    ('vaga.aprovar', 'Registrar aprovação / devolver ao RH', 'Vagas', 5),
    ('vaga.responsavel', 'Definir ou trocar o Responsável RH', 'Vagas', 6),
    ('cand.gerenciar', 'Adicionar, mover e remover candidatos', 'Candidatos', 7),
    ('cand.dados', 'Ver dados pessoais do candidato', 'Candidatos', 8),
    ('entrevista.gerenciar', 'Agendar, reagendar e cancelar entrevistas', 'Candidatos', 9),
    ('relatorios', 'Relatórios e exportação CSV', 'Análise', 10),
    ('historico', 'Ver histórico de alterações', 'Análise', 11),
    ('admin.cadastros', 'Usuários, cargos e permissões', 'Administração', 12),
]
T, R = 'total', 'restrito'
MATRIZ = {
    'ADMIN': {p[0]: T for p in PERMISSOES},
    'RH_GESTAO': {p[0]: T for p in PERMISSOES if p[0] != 'admin.cadastros'},
    'RH_RECRUTADOR': {'vaga.criar': T, 'vaga.editar': R, 'vaga.checklist': R, 'vaga.etapa': R, 'cand.gerenciar': R,
                      'cand.dados': T, 'entrevista.gerenciar': R, 'relatorios': T, 'historico': T},
    'RH_APOIO': {'cand.gerenciar': T, 'cand.dados': T, 'entrevista.gerenciar': T, 'historico': T},
    'GESTOR': {'vaga.criar': R, 'vaga.editar': R, 'cand.dados': R, 'entrevista.gerenciar': R, 'relatorios': R, 'historico': R},
    'DIRETORIA': {'vaga.criar': R, 'cand.dados': R, 'relatorios': R, 'historico': R},
    'CONSULTA': {'relatorios': T, 'historico': T},
}
CARGOS = [  # nome, descricao, perfil padrão
    ('Gerente de RH', 'Gestão de RH', 'RH_GESTAO'),
    ('Coordenador(a) de RH', 'Coordenação de RH', 'RH_GESTAO'),
    ('Analista de RH', 'Recrutamento & Seleção', 'RH_RECRUTADOR'),
    ('Assistente de RH', 'Apoio ao RH', 'RH_APOIO'),
    ('Estagiário(a) de RH', 'Apoio ao RH', 'RH_APOIO'),
    ('Gerente / Gestor(a) de área', 'Gestor solicitante de vagas', 'GESTOR'),
    ('MD (Diretor de departamento)', 'Diretoria do departamento', 'DIRETORIA'),
    ('Analista de TI / Suporte', 'Administração do sistema', 'ADMIN'),
    ('Auditoria / Compliance', 'Consulta', 'CONSULTA'),
]


def upgrade():
    perfis = op.create_table(
        'perfis',
        sa.Column('codigo', sa.String(30), primary_key=True),
        sa.Column('nome', sa.String(80), nullable=False),
        sa.Column('descricao', sa.String(255)),
        sa.Column('escopo', sa.String(20), nullable=False, server_default='todas'),
        sa.Column('ordem', sa.SmallInteger, nullable=False, server_default='0'),
        **OPT)
    permissoes = op.create_table(
        'permissoes',
        sa.Column('codigo', sa.String(40), primary_key=True),
        sa.Column('descricao', sa.String(120), nullable=False),
        sa.Column('grupo', sa.String(40), nullable=False),
        sa.Column('ordem', sa.SmallInteger, nullable=False, server_default='0'),
        **OPT)
    pp = op.create_table(
        'perfil_permissoes',
        sa.Column('perfil_codigo', sa.String(30),
                  sa.ForeignKey('perfis.codigo', name='fk_rh_pp_perfil', ondelete='CASCADE'), primary_key=True),
        sa.Column('permissao_codigo', sa.String(40),
                  sa.ForeignKey('permissoes.codigo', name='fk_rh_pp_perm', ondelete='CASCADE'), primary_key=True),
        sa.Column('alcance', sa.String(10), nullable=False, server_default='total'),
        **OPT)
    op.bulk_insert(perfis, [dict(codigo=c, nome=n, descricao=d, escopo=e, ordem=o) for c, n, d, e, o in PERFIS])
    op.bulk_insert(permissoes, [dict(codigo=c, descricao=d, grupo=g, ordem=o) for c, d, g, o in PERMISSOES])
    op.bulk_insert(pp, [dict(perfil_codigo=p, permissao_codigo=k, alcance=a) for p, m in MATRIZ.items() for k, a in m.items()])

    # cargos: perfil padrão + novos cargos
    op.add_column('cargos', sa.Column('perfil_padrao', sa.String(30), nullable=True))
    op.create_foreign_key('fk_rh_cargo_perfil', 'cargos', 'perfis', ['perfil_padrao'], ['codigo'], ondelete='SET NULL')
    bind = op.get_bind()
    for nome, desc, perfil in CARGOS:
        existe = bind.execute(sa.text('SELECT id FROM cargos WHERE nome = :n'), {'n': nome}).first()
        if existe:
            bind.execute(sa.text('UPDATE cargos SET perfil_padrao = :p WHERE id = :i'), {'p': perfil, 'i': existe[0]})
        else:
            bind.execute(sa.text('INSERT INTO cargos (nome, descricao, perfil_padrao, ativo) VALUES (:n, :d, :p, 1)'),
                         {'n': nome, 'd': desc, 'p': perfil})

    # usuarios: perfil texto -> perfil_codigo (FK) + campos de login
    op.add_column('usuarios', sa.Column('perfil_codigo', sa.String(30), nullable=True))
    op.execute("UPDATE usuarios SET perfil_codigo = CASE perfil "
               "WHEN 'Administrador' THEN 'ADMIN' WHEN 'RH' THEN 'RH_RECRUTADOR' "
               "WHEN 'Gestor' THEN 'GESTOR' ELSE 'CONSULTA' END")
    op.alter_column('usuarios', 'perfil_codigo', existing_type=sa.String(30), nullable=False)
    op.create_foreign_key('fk_rh_usu_perfil', 'usuarios', 'perfis', ['perfil_codigo'], ['codigo'])
    op.drop_column('usuarios', 'perfil')
    op.add_column('usuarios', sa.Column('senha_hash', sa.String(255), nullable=True))
    op.add_column('usuarios', sa.Column('trocar_senha', sa.Boolean, nullable=False, server_default=sa.false()))
    op.add_column('usuarios', sa.Column('ultimo_acesso', sa.DateTime, nullable=True))


def downgrade():
    op.add_column('usuarios', sa.Column('perfil', sa.String(20), nullable=False, server_default='RH'))
    op.execute("UPDATE usuarios SET perfil = CASE perfil_codigo WHEN 'ADMIN' THEN 'Administrador' "
               "WHEN 'GESTOR' THEN 'Gestor' WHEN 'DIRETORIA' THEN 'Gestor' WHEN 'CONSULTA' THEN 'Consulta' ELSE 'RH' END")
    for col in ('ultimo_acesso', 'trocar_senha', 'senha_hash'):
        op.drop_column('usuarios', col)
    op.drop_constraint('fk_rh_usu_perfil', 'usuarios', type_='foreignkey')
    op.drop_column('usuarios', 'perfil_codigo')
    op.drop_constraint('fk_rh_cargo_perfil', 'cargos', type_='foreignkey')
    op.drop_column('cargos', 'perfil_padrao')
    op.drop_table('perfil_permissoes')
    op.drop_table('permissoes')
    op.drop_table('perfis')
