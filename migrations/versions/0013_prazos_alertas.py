"""0013 — Prazo por etapa e alertas (v0.20).

- vagas.data_etapa: dia em que a vaga entrou na etapa atual (base dos alertas de vaga parada).
  As vagas existentes recebem a data mais recente disponível (conclusão, publicação, início ou registro).
- Limites padrão dos alertas em parametros (podem ser alterados na tela Minha área).
"""
from alembic import op

revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None


def upgrade():
    op.execute('ALTER TABLE vagas ADD COLUMN data_etapa DATE NULL')
    op.execute('UPDATE vagas SET data_etapa = COALESCE(data_conclusao, data_publicacao, data_inicio, data_solicitacao)')
    for chave, valor in (('alerta_dias_vaga', '10'), ('alerta_dias_cand', '7'), ('alerta_dias_proposta', '5')):
        op.execute(f"INSERT INTO parametros (chave, valor) SELECT '{chave}', '{valor}' FROM DUAL "
                   f"WHERE NOT EXISTS (SELECT 1 FROM parametros WHERE chave = '{chave}')")


def downgrade():
    op.execute("DELETE FROM parametros WHERE chave IN ('alerta_dias_vaga', 'alerta_dias_cand', 'alerta_dias_proposta')")
    op.execute('ALTER TABLE vagas DROP COLUMN data_etapa')
