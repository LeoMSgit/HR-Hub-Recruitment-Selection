"""Bloco B — departamentos com Diretor/MD, Presidente, vínculo com usuários e novo fluxo.

- departamentos: + diretor, email_diretor (md e email_md já existiam). Preenche nomes genéricos
  ("Diretor <código>", "MD <código>") onde estiver vazio.
- parametros (nova): presidente_nome, presidente_email, depto_rh (departamento do RH = 'HR&GA').
- vagas: + solicitante_id e responsavel_id (FK usuarios, SET NULL). Preenche pelo nome atual.
- Etapas: a etapa 3 "Aprovação" sai do app (a requisição chega aprovada pelo Approvals).
  Vagas nas etapas 4–7 passam a 3–6; vagas que estavam na 3 passam a 3 (Alinhamento e abertura).
- vaga_aprovacoes passa a guardar o CONTROLE das aprovações da contratação; os registros
  antigos (aprovação de abertura) são removidos.

Revision ID: 0007
Revises: 0006
"""
import sqlalchemy as sa
from alembic import op

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None

OPT = dict(mysql_engine='InnoDB', mysql_charset='utf8mb4', mysql_collate='utf8mb4_unicode_ci')


def upgrade():
    op.add_column('departamentos', sa.Column('diretor', sa.String(120), nullable=True))
    op.add_column('departamentos', sa.Column('email_diretor', sa.String(160), nullable=True))
    op.execute("UPDATE departamentos SET diretor = CONCAT('Diretor ', codigo) WHERE diretor IS NULL OR diretor = ''")
    op.execute("UPDATE departamentos SET md = CONCAT('MD ', codigo) WHERE md IS NULL OR md = ''")

    par = op.create_table(
        'parametros',
        sa.Column('chave', sa.String(40), primary_key=True),
        sa.Column('valor', sa.String(255)),
        **OPT)
    op.bulk_insert(par, [dict(chave='presidente_nome', valor='Presidente'),
                         dict(chave='presidente_email', valor=None),
                         dict(chave='depto_rh', valor='HR&GA')])

    op.add_column('vagas', sa.Column('solicitante_id', sa.Integer, nullable=True))
    op.add_column('vagas', sa.Column('responsavel_id', sa.Integer, nullable=True))
    op.create_foreign_key('fk_rh_vagas_solic', 'vagas', 'usuarios', ['solicitante_id'], ['id'], ondelete='SET NULL')
    op.create_foreign_key('fk_rh_vagas_resp', 'vagas', 'usuarios', ['responsavel_id'], ['id'], ondelete='SET NULL')
    op.execute('UPDATE vagas v JOIN usuarios u ON u.nome = v.responsavel SET v.responsavel_id = u.id')
    op.execute('UPDATE vagas v JOIN usuarios u ON u.nome = v.solicitante SET v.solicitante_id = u.id')

    op.execute('UPDATE vagas SET etapa = etapa - 1 WHERE etapa >= 4')
    op.execute('DELETE FROM vaga_aprovacoes')
    op.execute("UPDATE permissoes SET descricao = 'Registrar o controle das aprovações da contratação' "
               "WHERE codigo = 'vaga.aprovar'")


def downgrade():
    op.execute("UPDATE permissoes SET descricao = 'Registrar aprovação / devolver ao RH' WHERE codigo = 'vaga.aprovar'")
    op.execute('DELETE FROM vaga_aprovacoes')
    op.execute('UPDATE vagas SET etapa = etapa + 1 WHERE etapa >= 3')
    op.drop_constraint('fk_rh_vagas_resp', 'vagas', type_='foreignkey')
    op.drop_constraint('fk_rh_vagas_solic', 'vagas', type_='foreignkey')
    op.drop_column('vagas', 'responsavel_id')
    op.drop_column('vagas', 'solicitante_id')
    op.drop_table('parametros')
    op.drop_column('departamentos', 'email_diretor')
    op.drop_column('departamentos', 'diretor')
