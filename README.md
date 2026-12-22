# HR Hub — Recruitment & Selection

Internal recruitment portal: job requisitions, approvals, candidates and talent pool, interviews, offers, reports, access logs and LGPD (Brazilian data protection) compliance.

**Stack:** Python | NiceGUI | MySQL | Alembic | Caddy (HTTPS proxy, optional)

**Languages:** Portuguese and English (selector in the interface) - Dates in DD/MM/YYYY.

## Requirements
- Python 3.11+
- MySQL 8
- Git

## Installation

```powershell
git clone https://github.com/LeoMSgit/HR---Recruitment-Portal.git
cd HR---Recruitment-Portal
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Create an empty MySQL database:

```sql
CREATE DATABASE centralrh CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

Apply the migrations and create the Developer user:

```powershell
alembic upgrade head
python criar_developer.py
```

## Running

```powershell
$env:RH_HOST = '127.0.0.1'
$env:RH_PORT = '8080'
$env:RH_HTTPS = '0'
python main.py
```

Open http://127.0.0.1:8080. The MySQL password is requested at startup.

To use Caddy (HTTPS), set `RH_HTTPS=1` and run Caddy with the `Caddyfile` in a second terminal.

## Environment variables

| Variable | Purpose | Default |
|---|---|---|
| `RH_HOST` | Listening address | `127.0.0.1` |
| `RH_PORT` | Port | `8080` |
| `RH_HTTPS` | `1` when behind Caddy (secure cookie) | `0` |
| `RH_ANEXOS` | Folder for résumés and attachments | `./anexos` |

## Project structure
- `main.py` — application entry point
- `core/` — session, permissions, business rules and portal modules
- `db.py` — MySQL access layer
- `migrations/` — Alembic migrations (0001 to 0017)
- `traducoes/` — English translations
- `tests/` — tests

## Data
This repository contains **code only**. Records are stored in MySQL and files in the `anexos/` folder, both excluded from Git.

## Versioning
Each release is tagged (`v0.37`, `v0.38`…). List tags with `git tag`. Check out a version with `git checkout v0.37`.

## Author
Leonardo Miguel dos Santos

[![Linkedin](https://img.shields.io/badge/-LinkedIn/leomsantos-blue?style=flat-square&logo=Linkedin&logoColor=white&link=https://www.linkedin.com/in/leomsantos/)](https://www.linkedin.com/in/leomsantos/)
[![Gmail Badge](https://img.shields.io/badge/-leonardo@lmsdevs.com-D14836?style=flat-square&logo=Gmail&logoColor=white)](leonardo@lmsdevs.com)
[![GitHub](https://img.shields.io/github/followers/LeoMSgit?label=follow&style=social)](https://github.com/LeoMSgit)
