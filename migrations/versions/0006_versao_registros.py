"""Controle de versão por registro (gravação pontual com detecção de conflito).

- Adiciona a coluna `versao` (INT, padrão 1) em vagas, candidatos e entrevistas.
- Garante que o `id` dessas tabelas seja AUTO_INCREMENT: a partir da v0.11 o
  MySQL gera o id dos novos registros (antes o app calculava o próximo id em memória).

Revision ID: 0006
Revises: 0005
"""
import sqlalchemy as sa
from alembic import op

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None

TABELAS = ('vagas', 'candidatos', 'entrevistas')


def upgrade():
    bind = op.get_bind()
    for t in TABELAS:
        op.add_column(t, sa.Column('versao', sa.Integer(), nullable=False, server_default='1'))
    for t in TABELAS:
        tipo, extra = bind.execute(sa.text(
            "SELECT COLUMN_TYPE, EXTRA FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :t AND COLUMN_NAME = 'id'"), {'t': t}).first()
        if 'auto_increment' not in (extra or '').lower():
            # mesmo tipo da coluna; só acrescenta AUTO_INCREMENT (as FKs continuam válidas)
            bind.execute(sa.text('SET FOREIGN_KEY_CHECKS = 0'))
            try:
                bind.execute(sa.text(f'ALTER TABLE {t} MODIFY id {tipo} NOT NULL AUTO_INCREMENT'))
            finally:
                bind.execute(sa.text('SET FOREIGN_KEY_CHECKS = 1'))


def downgrade():
    for t in TABELAS:
        op.drop_column(t, 'versao')
