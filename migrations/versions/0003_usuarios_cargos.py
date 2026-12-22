"""Cadastros administrativos: cargos e usuários do portal.

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None

OPT = dict(mysql_engine='InnoDB', mysql_charset='utf8mb4', mysql_collate='utf8mb4_unicode_ci')


def upgrade():
    cargos = op.create_table(
        'cargos',
        sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),
        sa.Column('nome', sa.String(80), nullable=False),
        sa.Column('descricao', sa.String(255)),
        sa.Column('ativo', sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column('criado_em', sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('nome', name='uq_rh_cargos_nome'),
        **OPT)

    op.create_table(
        'usuarios',
        sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),
        sa.Column('nome', sa.String(120), nullable=False),
        sa.Column('email', sa.String(160), nullable=False),
        sa.Column('cargo_id', sa.Integer, sa.ForeignKey('cargos.id', name='fk_rh_usu_cargo', ondelete='RESTRICT'), nullable=False),
        sa.Column('departamento', sa.String(20),
                  sa.ForeignKey('departamentos.codigo', name='fk_rh_usu_depto', ondelete='SET NULL', onupdate='CASCADE')),
        sa.Column('perfil', sa.String(20), nullable=False, server_default='RH'),
        sa.Column('ativo', sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column('criado_em', sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('email', name='uq_rh_usuarios_email'),
        **OPT)

    # Responsáveis de RH que já existiam fixos no código
    op.bulk_insert(cargos, [dict(id=1, nome='Analista de RH', descricao='Recrutamento & Seleção', ativo=True)])
    op.execute("INSERT INTO usuarios (nome, email, cargo_id, departamento, perfil, ativo) VALUES "
               "('Thaís Sousa', 'thais.sousa@exemplo.com', 1, NULL, 'RH', 1), "
               "('Carla Lima', 'carla.lima@exemplo.com', 1, NULL, 'RH', 1)")


def downgrade():
    op.drop_table('usuarios')
    op.drop_table('cargos')
