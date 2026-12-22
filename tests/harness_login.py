"""Ambiente de teste: carrega core/rede.py e paginas/login.py REAIS com stubs mínimos (banco, sessão, registro de acessos)."""
import re, sys, time, types
from pathlib import Path
db = types.ModuleType('db'); db.CHAMADAS = []
db.existe_login = lambda: True
def _aut(m, s):
    db.CHAMADAS.append(('autenticar', m))
    return 1 if (m == 'rh@x.com' and s == 'Senha1234') else None
db.autenticar = _aut
db.carregar_cadastros = lambda *a: None
sys.modules['db'] = db
from nicegui import app, ui
RAIZ = Path(__file__).resolve().parent.parent
ns = {'__name__': 'h', 'db': db, 'CSS': '', 'USUARIOS': [], 'CARGOS': [], 'ACESSOS': [], 'IP_ATUAL': ['10.44.130.77'],
      'EMAIL_OK': re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$'), 'BASE_DIR': Path('.'),
      'sessao': lambda: None, 'atualizar_responsaveis': lambda: None, 'senha_fraca': lambda s: None, 'log': lambda *a, **k: None,
      '_tentar': lambda f, *a, **k: f(*a, **k)}
ns['registrar_acesso'] = lambda ev, det='', email=None: ns['ACESSOS'].append((ev, det, email))
exec(compile((RAIZ / 'core/rede.py').read_text(encoding='utf-8'), 'rede.py', 'exec'), ns)
ns['ip_cliente'] = lambda: ns['IP_ATUAL'][0]          # o IP "de quem acessa" é controlado pelo teste
exec(compile((RAIZ / 'paginas/login.py').read_text(encoding='utf-8'), 'login.py', 'exec'), ns)
db.NS = ns   # o teste lê o estado por aqui
ns['entrar'] = lambda uid: ns['ACESSOS'].append(('entrou', '', uid))   # não navega: só registra
@ui.page('/')
def inicio():
    ui.label('Início')
ui.run(storage_secret='t', show=False, reload=False)
