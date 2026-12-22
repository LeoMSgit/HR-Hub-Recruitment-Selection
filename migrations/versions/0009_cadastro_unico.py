"""0009 — Cadastro único de candidatos (pessoas) e observações.

- Cria a tabela pessoas (um registro por pessoa).
- candidatos passa a ser a CANDIDATURA (pessoa x vaga) e ganha pessoa_id.
- Candidaturas existentes com o mesmo e-mail viram a mesma pessoa.
  Sem e-mail, cada candidatura vira uma pessoa separada (não junta homônimos).
- Cria a tabela observacoes (comentários da equipe sobre a pessoa ou uma candidatura).
"""
from alembic import op
import sqlalchemy as sa

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE pessoas (
            id INT AUTO_INCREMENT PRIMARY KEY,
            nome VARCHAR(120) NOT NULL,
            email VARCHAR(160) NULL,
            telefone VARCHAR(40) NULL,
            linkedin VARCHAR(255) NULL,
            competencias VARCHAR(500) NULL,
            resumo TEXT NULL,
            criado_em DATE NULL,
            versao INT NOT NULL DEFAULT 1,
            KEY ix_pessoas_email (email),
            KEY ix_pessoas_nome (nome)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)
    op.execute('ALTER TABLE candidatos ADD COLUMN pessoa_id INT NULL')

    bind = op.get_bind()
    linhas = bind.execute(sa.text(
        'SELECT id, nome, email, competencias, data_etapa FROM candidatos ORDER BY data_etapa, id')).fetchall()
    grupos = {}
    for cid, nome, email, comp, dt in linhas:
        m = (email or '').strip().lower()
        chave = ('email', m) if m else ('id', cid)
        grupos.setdefault(chave, []).append((cid, nome, m, comp, dt))
    for regs in grupos.values():
        ult = regs[-1]  # dados mais recentes da pessoa
        r = bind.execute(sa.text('INSERT INTO pessoas (nome, email, competencias, criado_em, versao) '
                                 'VALUES (:n, :e, :c, :d, 1)'),
                         dict(n=ult[1], e=ult[2] or None, c=ult[3], d=regs[0][4]))
        pid = r.lastrowid
        upd = sa.text('UPDATE candidatos SET pessoa_id = :p WHERE id IN :ids').bindparams(
            sa.bindparam('ids', expanding=True))
        bind.execute(upd, dict(p=pid, ids=[x[0] for x in regs]))

    op.execute('ALTER TABLE candidatos MODIFY pessoa_id INT NOT NULL')
    op.execute('ALTER TABLE candidatos ADD CONSTRAINT fk_candidatos_pessoa '
               'FOREIGN KEY (pessoa_id) REFERENCES pessoas(id)')
    op.execute("""
        CREATE TABLE observacoes (
            id INT AUTO_INCREMENT PRIMARY KEY,
            pessoa_id INT NOT NULL,
            candidato_id INT NULL,
            quando DATETIME NOT NULL,
            autor VARCHAR(120) NULL,
            texto TEXT NOT NULL,
            KEY ix_obs_pessoa (pessoa_id),
            CONSTRAINT fk_obs_pessoa FOREIGN KEY (pessoa_id) REFERENCES pessoas(id) ON DELETE CASCADE,
            CONSTRAINT fk_obs_candidato FOREIGN KEY (candidato_id) REFERENCES candidatos(id) ON DELETE SET NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)


def downgrade():
    op.execute('DROP TABLE observacoes')
    op.execute('ALTER TABLE candidatos DROP FOREIGN KEY fk_candidatos_pessoa')
    op.execute('ALTER TABLE candidatos DROP COLUMN pessoa_id')
    op.execute('DROP TABLE pessoas')
