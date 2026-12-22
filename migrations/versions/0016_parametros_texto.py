"""0016 — Listas configuráveis (v0.27): amplia parametros.valor para TEXT.

As listas editáveis (motivos da vaga, tipos de entrevista, itens do checklist) são guardadas como
JSON na tabela parametros. O campo valor era VARCHAR(255), pequeno demais para listas maiores.
Os valores já existentes são preservados.
"""
from alembic import op

revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None


def upgrade():
    op.execute('ALTER TABLE parametros MODIFY valor TEXT NULL')


def downgrade():
    # Volta para VARCHAR(255). Falha se existir valor maior que 255 (por exemplo, uma lista longa) — nesse caso,
    # restaure primeiro as listas para o padrão na tela "Listas configuráveis".
    op.execute('ALTER TABLE parametros MODIFY valor VARCHAR(255) NULL')
