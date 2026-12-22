"""0017 — Indicação de colaborador MCB (v0.30).

Acrescenta à tabela pessoas os dados de indicação: se o candidato foi indicado por um colaborador MCB,
nome, e-mail e departamento do colaborador e notas. Cadastros existentes ficam como "não indicado".
Na anonimização (LGPD), nome, e-mail e notas da indicação são apagados; na exclusão a pedido, a linha inteira sai.
"""
from alembic import op
import sqlalchemy as sa

revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('pessoas', sa.Column('indicado', sa.Boolean(), nullable=False, server_default=sa.text('0')))
    op.add_column('pessoas', sa.Column('indicacao_nome', sa.String(120), nullable=True))
    op.add_column('pessoas', sa.Column('indicacao_email', sa.String(160), nullable=True))
    op.add_column('pessoas', sa.Column('indicacao_depto', sa.String(50), nullable=True))
    op.add_column('pessoas', sa.Column('indicacao_notas', sa.Text(), nullable=True))


def downgrade():
    for col in ('indicacao_notas', 'indicacao_depto', 'indicacao_email', 'indicacao_nome', 'indicado'):
        op.drop_column('pessoas', col)
