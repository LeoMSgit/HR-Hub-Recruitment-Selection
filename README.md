# Central de RH — Recrutamento & Seleção

Portal interno de recrutamento: requisição de vagas, aprovações, candidatos e banco de talentos, entrevistas, propostas, relatórios, registro de acessos e LGPD.

**Stack:** Python · NiceGUI · MySQL · Alembic · Caddy (proxy HTTPS, opcional)
**Idiomas:** Português e English (seletor na interface). Datas em DD/MM/AAAA.

## Requisitos
- Python 3.11+
- MySQL 8
- Git

## Instalação

```powershell
git clone https://github.com/LeoMSgit/HR---Recruitment-Portal.git
cd HR---Recruitment-Portal
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Crie um banco vazio no MySQL:

```sql
CREATE DATABASE centralrh CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

Aplique as migrações e crie o usuário Developer:

```powershell
alembic upgrade head
python criar_developer.py
```

## Executar

```powershell
$env:RH_HOST = '127.0.0.1'
$env:RH_PORT = '8080'
$env:RH_HTTPS = '0'
python main.py
```

Acesse http://127.0.0.1:8080. A senha do MySQL é pedida ao iniciar.

Com Caddy (HTTPS), use `RH_HTTPS=1` e rode o Caddy com o `Caddyfile` em outro terminal.

## Variáveis de ambiente

| Variável | Uso | Padrão |
|---|---|---|
| `RH_HOST` | Endereço de escuta | `127.0.0.1` |
| `RH_PORT` | Porta | `8080` |
| `RH_HTTPS` | `1` quando atrás do Caddy (cookie seguro) | `0` |
| `RH_ANEXOS` | Pasta dos currículos e anexos | `./anexos` |

## Estrutura
- `main.py` — inicialização
- `core/` — sessão, permissões, regras e módulos do portal
- `db.py` — acesso ao MySQL
- `migrations/` — migrações Alembic (0001 a 0017)
- `traducoes/` — textos em inglês
- `tests/` — testes

## Dados
Este repositório contém **apenas o código**. Cadastros ficam no MySQL e arquivos na pasta `anexos/`, ambos fora do Git.

## Versionamento
Cada versão recebe uma tag (`v0.37`, `v0.38`…). Para ver: `git tag`. Para voltar a uma versão: `git checkout v0.37`.

## Autoria
HR&GA - IT Team | Leonardo Santos — leonardo@lmsdevs.com
