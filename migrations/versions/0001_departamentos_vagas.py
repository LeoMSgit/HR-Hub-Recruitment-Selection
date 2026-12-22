"""Cria a estrutura inicial de departamentos e vagas."""

from alembic import op
import sqlalchemy as sa

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'departamentos',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('codigo', sa.String(50), nullable=False),
        sa.Column('nome', sa.String(120), nullable=False),
        sa.UniqueConstraint('codigo', name='uq_departamentos_codigo'),
        mysql_engine='InnoDB', mysql_charset='utf8mb4',
    )
    op.create_table(
        'vagas',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('titulo', sa.String(120), nullable=False),
        sa.Column('departamento_id', sa.Integer(), nullable=False),
        sa.Column('etapa', sa.SmallInteger(), nullable=False, server_default=sa.text('1')),
        sa.Column('responsavel', sa.String(120), nullable=False),
        sa.Column('recebida', sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(['departamento_id'], ['departamentos.id'], name='fk_vagas_departamento'),
        sa.CheckConstraint('etapa BETWEEN 1 AND 7', name='ck_vagas_etapa'),
        mysql_engine='InnoDB', mysql_charset='utf8mb4',
    )
    op.create_index('ix_vagas_departamento_id', 'vagas', ['departamento_id'])


def downgrade():
    op.drop_table('vagas')
    op.drop_table('departamentos')
