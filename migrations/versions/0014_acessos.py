"""0014 — Registro de acessos (LGPD 4.2) e tempo de sessão (4.1) (v0.22)."""
from alembic import op

revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE acessos (
            id BIGINT AUTO_INCREMENT PRIMARY KEY,
            quando DATETIME NOT NULL,
            usuario_id INT NULL,
            email VARCHAR(160) NULL,
            evento VARCHAR(30) NOT NULL,
            detalhe VARCHAR(500) NULL,
            ip VARCHAR(64) NULL,
            KEY ix_acessos_quando (quando),
            KEY ix_acessos_usuario (usuario_id),
            KEY ix_acessos_evento (evento)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)
    op.execute("INSERT INTO parametros (chave, valor) SELECT 'sessao_minutos', '30' FROM DUAL "
               "WHERE NOT EXISTS (SELECT 1 FROM parametros WHERE chave = 'sessao_minutos')")


def downgrade():
    op.execute("DELETE FROM parametros WHERE chave = 'sessao_minutos'")
    op.execute('DROP TABLE acessos')
