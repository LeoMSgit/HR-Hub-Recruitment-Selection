"""0011 — Entrevistas: entrevistadores, parecer, modalidade e preparação para Teams/Bookings.

- entrevistas: modalidade (teams/presencial), local presencial, campos do evento externo
  (provedor, id do evento, status, última sincronização) e link_teams maior (links do Teams passam de 255).
- entrevista_entrevistadores: quem entrevista (usuários do portal).
- entrevista_pareceres: um parecer por entrevistador e entrevista.
- integracao_fila: pedidos de criar/atualizar/cancelar reunião no Teams ou no Bookings.
"""
from alembic import op

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE entrevistas
            MODIFY link_teams VARCHAR(1024) NULL,
            ADD COLUMN modalidade VARCHAR(20) NOT NULL DEFAULT 'teams',
            ADD COLUMN local_presencial VARCHAR(160) NULL,
            ADD COLUMN ext_provedor VARCHAR(20) NULL,
            ADD COLUMN ext_evento_id VARCHAR(512) NULL,
            ADD COLUMN ext_status VARCHAR(20) NULL,
            ADD COLUMN ext_sincronizado_em DATETIME NULL
    """)
    op.execute("""
        CREATE TABLE entrevista_entrevistadores (
            entrevista_id INT NOT NULL,
            usuario_id INT NOT NULL,
            PRIMARY KEY (entrevista_id, usuario_id),
            KEY ix_ee_usuario (usuario_id),
            CONSTRAINT fk_ee_entrevista FOREIGN KEY (entrevista_id) REFERENCES entrevistas(id) ON DELETE CASCADE,
            CONSTRAINT fk_ee_usuario FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)
    op.execute("""
        CREATE TABLE entrevista_pareceres (
            id INT AUTO_INCREMENT PRIMARY KEY,
            entrevista_id INT NOT NULL,
            usuario_id INT NOT NULL,
            autor VARCHAR(120) NULL,
            nota TINYINT NOT NULL,
            recomendacao VARCHAR(20) NOT NULL,
            pontos_fortes TEXT NULL,
            pontos_atencao TEXT NULL,
            quando DATETIME NOT NULL,
            UNIQUE KEY uq_parecer (entrevista_id, usuario_id),
            CONSTRAINT fk_parecer_entrevista FOREIGN KEY (entrevista_id) REFERENCES entrevistas(id) ON DELETE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)
    op.execute("""
        CREATE TABLE integracao_fila (
            id INT AUTO_INCREMENT PRIMARY KEY,
            entrevista_id INT NOT NULL,
            acao VARCHAR(20) NOT NULL,
            provedor VARCHAR(20) NOT NULL,
            ext_evento_id VARCHAR(512) NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'pendente',
            tentativas INT NOT NULL DEFAULT 0,
            erro VARCHAR(1000) NULL,
            criado_em DATETIME NOT NULL,
            processado_em DATETIME NULL,
            KEY ix_fila_status (status)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)


def downgrade():
    op.execute('DROP TABLE integracao_fila')
    op.execute('DROP TABLE entrevista_pareceres')
    op.execute('DROP TABLE entrevista_entrevistadores')
    op.execute("""
        ALTER TABLE entrevistas
            DROP COLUMN ext_sincronizado_em, DROP COLUMN ext_status, DROP COLUMN ext_evento_id,
            DROP COLUMN ext_provedor, DROP COLUMN local_presencial, DROP COLUMN modalidade
    """)
