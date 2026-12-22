import os
import sys
from getpass import getpass

from alembic import context
from sqlalchemy import URL, create_engine, pool


def run_migrations():
    if context.is_offline_mode():
        context.configure(dialect_name='mysql', literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
        return

    if not sys.stdin.isatty():
        raise SystemExit('Execute pelo terminal para digitar a senha do MySQL.')
    url = URL.create(
        'mysql+pymysql',
        username=os.getenv('CENTRAL_RH_MYSQL_USER', 'root'),
        password=getpass('Senha do MySQL: '),
        host='127.0.0.1',
        port=int(os.getenv('CENTRAL_RH_MYSQL_PORT', '3306')),
        database='central_rh',
        query={'charset': 'utf8mb4'},
    )
    engine = create_engine(url, poolclass=pool.NullPool)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()
