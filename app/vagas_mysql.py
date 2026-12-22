"""Persistencia de vagas para o schema Alembic 0001."""
import os
from datetime import date
from getpass import getpass

from sqlalchemy import URL, create_engine, text

from .vagas import RESPONSAVEIS, Vaga


class VagasMySQL:
    def __init__(self, engine):
        self.engine = engine

    def areas(self):
        with self.engine.connect() as conn:
            return list(conn.execute(text(
                'SELECT DISTINCT nome FROM departamentos ORDER BY nome'
            )).scalars())

    def listar(self, area=None, responsavel=None, status='Ativos', etapa=None):
        sql = ('SELECT v.id, v.titulo, d.nome AS area, v.etapa, '
               'v.responsavel, v.recebida FROM vagas v '
               'JOIN departamentos d ON d.id = v.departamento_id WHERE 1=1')
        params = {}
        if area:
            sql += ' AND d.nome = :area'
            params['area'] = area
        if responsavel:
            sql += ' AND v.responsavel = :responsavel'
            params['responsavel'] = responsavel
        if status == 'Ativos':
            sql += ' AND v.etapa <> 7'
        elif status == 'Concluídos':
            sql += ' AND v.etapa = 7'
        if etapa is not None:
            sql += ' AND v.etapa = :etapa'
            params['etapa'] = etapa
        sql += ' ORDER BY v.recebida DESC, v.id DESC'
        with self.engine.connect() as conn:
            return [Vaga(**row) for row in conn.execute(text(sql), params).mappings()]

    def criar(self, titulo, area, responsavel):
        titulo = (titulo or '').strip()
        if not 3 <= len(titulo) <= 120:
            raise ValueError('Informe um título com 3 a 120 caracteres.')
        if not area or responsavel not in RESPONSAVEIS:
            raise ValueError('Selecione uma área e um responsável válidos.')
        recebida = date.today()
        with self.engine.begin() as conn:
            deps = conn.execute(text(
                'SELECT id, nome FROM departamentos WHERE nome = :area LIMIT 2'
            ), {'area': area}).all()
            if len(deps) != 1:
                raise ValueError('A área selecionada não existe ou está duplicada no MySQL.')
            dep_id, nome = deps[0]
            result = conn.execute(text(
                'INSERT INTO vagas (titulo, departamento_id, etapa, responsavel, recebida) '
                'VALUES (:titulo, :departamento_id, 1, :responsavel, :recebida)'
            ), dict(titulo=titulo, departamento_id=dep_id,
                    responsavel=responsavel, recebida=recebida))
            vaga = Vaga(result.lastrowid, titulo, nome, 1, responsavel, recebida)
        return vaga


def conectar_mysql():
    url = URL.create(
        'mysql+pymysql', username='central_rh_app',
        password=getpass('Senha MySQL de central_rh_app: '),
        host='127.0.0.1', port=int(os.getenv('CENTRAL_RH_MYSQL_PORT', '3306')),
        database='central_rh', query={'charset': 'utf8mb4'},
    )
    repo = VagasMySQL(create_engine(url, pool_pre_ping=True))
    if not repo.areas():
        raise SystemExit('Nenhum departamento cadastrado em central_rh.')
    return repo
