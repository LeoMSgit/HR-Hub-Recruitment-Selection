"""0012 — Proposta, vagas com várias posições, campos adicionais da vaga e observações da vaga (v0.19).

- vagas: tipo de contrato, prioridade, prazo desejado e faixa salarial.
- propostas: uma proposta por candidatura (salário, início, situação).
- vaga_observacoes: comentários da equipe na vaga.
"""
from alembic import op

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE vagas
            ADD COLUMN tipo_contrato VARCHAR(20) NULL,
            ADD COLUMN prioridade VARCHAR(10) NOT NULL DEFAULT 'normal',
            ADD COLUMN prazo DATE NULL,
            ADD COLUMN salario_min DECIMAL(12,2) NULL,
            ADD COLUMN salario_max DECIMAL(12,2) NULL
    """)
    op.execute("""
        CREATE TABLE propostas (
            id INT AUTO_INCREMENT PRIMARY KEY,
            candidato_id INT NOT NULL,
            salario DECIMAL(12,2) NULL,
            data_inicio DATE NULL,
            status VARCHAR(12) NOT NULL DEFAULT 'enviada',
            observacao VARCHAR(500) NULL,
            autor VARCHAR(120) NULL,
            atualizado_em DATETIME NOT NULL,
            UNIQUE KEY uq_proposta_cand (candidato_id),
            CONSTRAINT fk_proposta_cand FOREIGN KEY (candidato_id) REFERENCES candidatos(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)
    op.execute("""
        CREATE TABLE vaga_observacoes (
            id INT AUTO_INCREMENT PRIMARY KEY,
            vaga_id INT NOT NULL,
            autor VARCHAR(120) NULL,
            texto TEXT NOT NULL,
            quando DATETIME NOT NULL,
            KEY ix_obs_vaga (vaga_id),
            CONSTRAINT fk_obs_vaga FOREIGN KEY (vaga_id) REFERENCES vagas(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)


def downgrade():
    op.execute('DROP TABLE vaga_observacoes')
    op.execute('DROP TABLE propostas')
    op.execute("""
        ALTER TABLE vagas
            DROP COLUMN salario_max, DROP COLUMN salario_min, DROP COLUMN prazo,
            DROP COLUMN prioridade, DROP COLUMN tipo_contrato
    """)
