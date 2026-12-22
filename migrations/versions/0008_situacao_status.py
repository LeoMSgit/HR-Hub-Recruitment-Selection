"""Bloco C — situação da vaga e status do candidato.

- vagas: + situacao ('ativa' | 'em_espera' | 'cancelada', padrão 'ativa') e motivo_situacao.
- candidatos: + status ('ativo' | 'reprovado' | 'desistente', padrão 'ativo') e motivo_saida.
Registros existentes ficam como 'ativa' / 'ativo'.

Revision ID: 0008
Revises: 0007
"""
import sqlalchemy as sa
from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('vagas', sa.Column('situacao', sa.String(20), nullable=False, server_default='ativa'))
    op.add_column('vagas', sa.Column('motivo_situacao', sa.String(255), nullable=True))
    op.create_index('ix_rh_vagas_situacao', 'vagas', ['situacao'])
    op.add_column('candidatos', sa.Column('status', sa.String(20), nullable=False, server_default='ativo'))
    op.add_column('candidatos', sa.Column('motivo_saida', sa.String(255), nullable=True))
    op.create_check_constraint('ck_rh_vagas_situacao', 'vagas', "situacao IN ('ativa', 'em_espera', 'cancelada')")
    op.create_check_constraint('ck_rh_cand_status', 'candidatos', "status IN ('ativo', 'reprovado', 'desistente')")


def downgrade():
    op.drop_constraint('ck_rh_cand_status', 'candidatos', type_='check')
    op.drop_constraint('ck_rh_vagas_situacao', 'vagas', type_='check')
    op.drop_column('candidatos', 'motivo_saida')
    op.drop_column('candidatos', 'status')
    op.drop_index('ix_rh_vagas_situacao', 'vagas')
    op.drop_column('vagas', 'motivo_situacao')
    op.drop_column('vagas', 'situacao')
