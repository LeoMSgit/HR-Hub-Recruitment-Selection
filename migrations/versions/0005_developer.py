"""Perfil Developer (usuário mestre), acima do Administrador, e cargo Developer.

O usuário em si é criado pelo script criar_developer.py (a senha não fica gravada em arquivo).

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    bind.execute(sa.text(
        "INSERT INTO perfis (codigo, nome, descricao, escopo, ordem) VALUES "
        "('DEV', 'Developer (master)', 'Usuário mestre: acesso total e irrestrito, acima do Administrador', 'todas', 0)"))
    bind.execute(sa.text(
        "INSERT INTO perfil_permissoes (perfil_codigo, permissao_codigo, alcance) "
        "SELECT 'DEV', codigo, 'total' FROM permissoes"))
    existe = bind.execute(sa.text("SELECT id FROM cargos WHERE nome = 'Developer'")).first()
    if existe:
        bind.execute(sa.text("UPDATE cargos SET perfil_padrao = 'DEV', ativo = 1 WHERE id = :i"), {'i': existe[0]})
    else:
        bind.execute(sa.text("INSERT INTO cargos (nome, descricao, perfil_padrao, ativo) "
                             "VALUES ('Developer', 'Desenvolvimento e manutenção do portal', 'DEV', 1)"))


def downgrade():
    bind = op.get_bind()
    bind.execute(sa.text("UPDATE usuarios SET perfil_codigo = 'ADMIN' WHERE perfil_codigo = 'DEV'"))
    bind.execute(sa.text("UPDATE cargos SET perfil_padrao = 'ADMIN' WHERE perfil_padrao = 'DEV'"))
    bind.execute(sa.text("DELETE FROM perfil_permissoes WHERE perfil_codigo = 'DEV'"))
    bind.execute(sa.text("DELETE FROM perfis WHERE codigo = 'DEV'"))
