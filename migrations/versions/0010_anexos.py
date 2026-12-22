"""0010 — Currículos e anexos dos candidatos (arquivos ficam no servidor, na pasta anexos/)."""
from alembic import op

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE anexos (
            id INT AUTO_INCREMENT PRIMARY KEY,
            pessoa_id INT NOT NULL,
            tipo VARCHAR(40) NOT NULL,
            nome_original VARCHAR(255) NOT NULL,
            arquivo VARCHAR(120) NOT NULL,
            tamanho INT NOT NULL,
            enviado_em DATETIME NOT NULL,
            enviado_por VARCHAR(120) NULL,
            KEY ix_anexos_pessoa (pessoa_id),
            UNIQUE KEY uq_anexos_arquivo (arquivo),
            CONSTRAINT fk_anexos_pessoa FOREIGN KEY (pessoa_id) REFERENCES pessoas(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)


def downgrade():
    op.execute('DROP TABLE anexos')
