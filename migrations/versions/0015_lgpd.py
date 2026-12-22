"""0015 — LGPD (v0.24): anonimização, registro de atendimentos e fila de exclusão de arquivos.

- pessoas.anonimizado_em: marca cadastros anonimizados (eles saem da memória do app).
- lgpd_registros: registro mínimo de cada exclusão a pedido ou anonimização (sem dados pessoais do titular).
- anexos_exclusao_pendente: arquivos já removidos do banco que ainda precisam sair do disco (com nova tentativa).
- parametros.rh_retencao_meses: prazo de guarda (padrão 48 meses).
"""
from alembic import op

revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None


def upgrade():
    op.execute('ALTER TABLE pessoas ADD COLUMN anonimizado_em DATETIME NULL')
    op.execute("""
        CREATE TABLE lgpd_registros (
            id INT AUTO_INCREMENT PRIMARY KEY,
            quando DATETIME NOT NULL,
            tipo VARCHAR(20) NOT NULL,
            pessoa_ref INT NOT NULL,
            usuario_id INT NULL,
            responsavel VARCHAR(120) NULL,
            data_pedido DATE NULL,
            canal VARCHAR(40) NULL,
            observacao VARCHAR(500) NULL,
            n_candidaturas INT NOT NULL DEFAULT 0,
            n_entrevistas INT NOT NULL DEFAULT 0,
            n_anexos INT NOT NULL DEFAULT 0,
            externos_cancelar INT NOT NULL DEFAULT 0,
            externos_revisar INT NOT NULL DEFAULT 0,
            KEY ix_lgpd_quando (quando),
            KEY ix_lgpd_pessoa (pessoa_ref)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)
    op.execute("""
        CREATE TABLE anexos_exclusao_pendente (
            id INT AUTO_INCREMENT PRIMARY KEY,
            arquivo VARCHAR(120) NOT NULL,
            registro_id INT NULL,
            criado_em DATETIME NOT NULL,
            tentativas INT NOT NULL DEFAULT 0,
            ultimo_erro VARCHAR(300) NULL,
            UNIQUE KEY uq_pend_arquivo (arquivo)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)
    op.execute("INSERT INTO parametros (chave, valor) SELECT 'rh_retencao_meses', '48' FROM DUAL "
               "WHERE NOT EXISTS (SELECT 1 FROM parametros WHERE chave = 'rh_retencao_meses')")


def downgrade():
    op.execute("DELETE FROM parametros WHERE chave = 'rh_retencao_meses'")
    op.execute('DROP TABLE anexos_exclusao_pendente')
    op.execute('DROP TABLE lgpd_registros')
    op.execute('ALTER TABLE pessoas DROP COLUMN anonimizado_em')
