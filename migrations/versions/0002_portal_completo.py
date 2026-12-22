"""Estrutura completa do portal (vagas, checklist, aprovações, candidatos, entrevistas, histórico).

As tabelas da v0.1 (vagas e departamentos) são preservadas como *_v01_backup.

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None

OPT = dict(mysql_engine='InnoDB', mysql_charset='utf8mb4', mysql_collate='utf8mb4_unicode_ci')
AREAS = ['FSD', 'TI', 'Finanças', 'GA', 'HR&GA', 'LGD', 'COR', 'MSD']


def upgrade():
    existentes = sa.inspect(op.get_bind()).get_table_names()
    for t in ('vagas', 'departamentos'):
        if t in existentes:
            op.rename_table(t, f'{t}_v01_backup')

    dep = op.create_table(
        'departamentos',
        sa.Column('codigo', sa.String(20), primary_key=True),
        sa.Column('nome', sa.String(100)),
        sa.Column('md', sa.String(120)),
        sa.Column('email_md', sa.String(160)),
        sa.Column('ativo', sa.Boolean, nullable=False, server_default=sa.true()),
        **OPT)
    op.bulk_insert(dep, [dict(codigo=a, nome=a, ativo=True) for a in AREAS])

    op.create_table(
        'vagas',
        sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),
        sa.Column('titulo', sa.String(120), nullable=False),
        sa.Column('area', sa.String(20), sa.ForeignKey('departamentos.codigo', name='fk_rh_vagas_area'), nullable=False),
        sa.Column('solicitante', sa.String(120)),
        sa.Column('responsavel', sa.String(120)),
        sa.Column('motivo', sa.String(40)),
        sa.Column('posicoes', sa.Integer, nullable=False, server_default='1'),
        sa.Column('local', sa.String(120)),
        sa.Column('descricao', sa.Text),
        sa.Column('etapa', sa.SmallInteger, nullable=False, server_default='1'),
        sa.Column('data_solicitacao', sa.Date, nullable=False),
        sa.Column('data_inicio', sa.Date),
        sa.Column('data_publicacao', sa.Date),
        sa.Column('data_conclusao', sa.Date),
        sa.Column('criado_em', sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.Column('atualizado_em', sa.DateTime, nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()),
        **OPT)
    op.create_index('ix_rh_vagas_etapa', 'vagas', ['etapa'])

    op.create_table(
        'vaga_checklist',
        sa.Column('vaga_id', sa.Integer, sa.ForeignKey('vagas.id', name='fk_rh_chk_vaga', ondelete='CASCADE'), primary_key=True),
        sa.Column('item', sa.SmallInteger, primary_key=True),
        sa.Column('concluido', sa.Boolean, nullable=False, server_default=sa.false()),
        **OPT)

    op.create_table(
        'vaga_aprovacoes',
        sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),
        sa.Column('vaga_id', sa.Integer, sa.ForeignKey('vagas.id', name='fk_rh_apr_vaga', ondelete='CASCADE'), nullable=False),
        sa.Column('ordem', sa.SmallInteger, nullable=False),
        sa.Column('papel', sa.String(40), nullable=False),
        sa.Column('pessoa', sa.String(120)),
        sa.Column('aprovado', sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column('data_aprovacao', sa.Date),
        **OPT)

    op.create_table(
        'candidatos',
        sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),
        sa.Column('vaga_id', sa.Integer, sa.ForeignKey('vagas.id', name='fk_rh_cand_vaga', ondelete='CASCADE'), nullable=False),
        sa.Column('nome', sa.String(120), nullable=False),
        sa.Column('email', sa.String(160)),
        sa.Column('etapa', sa.SmallInteger, nullable=False, server_default='0'),
        sa.Column('data_etapa', sa.Date),
        sa.Column('competencias', sa.String(500)),
        **OPT)
    op.create_index('ix_rh_cand_vaga', 'candidatos', ['vaga_id'])

    op.create_table(
        'entrevistas',
        sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),
        sa.Column('candidato_id', sa.Integer, sa.ForeignKey('candidatos.id', name='fk_rh_ent_cand', ondelete='CASCADE'), nullable=False),
        sa.Column('data', sa.Date, nullable=False),
        sa.Column('hora_inicio', sa.String(5), nullable=False),
        sa.Column('hora_fim', sa.String(5), nullable=False),
        sa.Column('tipo', sa.String(60), nullable=False),
        sa.Column('link_teams', sa.String(500)),
        **OPT)
    op.create_index('ix_rh_ent_data', 'entrevistas', ['data'])

    op.create_table(
        'historico',
        sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),
        sa.Column('quando', sa.DateTime, nullable=False),
        sa.Column('vaga_id', sa.Integer, sa.ForeignKey('vagas.id', name='fk_rh_hist_vaga', ondelete='SET NULL')),
        sa.Column('texto', sa.String(500), nullable=False),
        **OPT)
    op.create_index('ix_rh_hist_quando', 'historico', ['quando'])


def downgrade():
    for t in ('historico', 'entrevistas', 'candidatos', 'vaga_aprovacoes', 'vaga_checklist', 'vagas', 'departamentos'):
        op.drop_table(t)
    existentes = sa.inspect(op.get_bind()).get_table_names()
    for t in ('departamentos', 'vagas'):
        if f'{t}_v01_backup' in existentes:
            op.rename_table(f'{t}_v01_backup', t)
