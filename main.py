"""Central de RH v0.25 — NiceGUI + MySQL (estrutura modular).

Executar:                    python main.py
Carregar dados de exemplo:   python main.py --exemplo   (só com o banco vazio)

Como os módulos se enxergam
---------------------------
O código foi dividido a partir do central_rh_v22.py sem mudar o comportamento. Os módulos são
carregados na ORDEM abaixo (a mesma do arquivo original) e compartilham um único conjunto de nomes:
  1. antes de executar cada módulo, ele recebe tudo o que os módulos anteriores definiram;
  2. depois de todos carregados, cada módulo recebe também os nomes dos módulos seguintes
     (necessário porque uma função pode chamar outra definida mais adiante).
Os dados em memória (VAGAS, CANDIDATOS, PARAM...) são sempre alterados "no lugar" (append, [:] =,
update), então todos os módulos enxergam os mesmos objetos.
Regra para código novo: NÃO reatribuir um nome global depois da carga (ex.: VAGAS = [...]);
altere no lugar (VAGAS[:] = [...]). Para um novo módulo, inclua-o em MODULOS na posição certa.
"""
import importlib.util
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

MODULOS = [
    'ui.estilo',
    'core.constantes',
    'core.idioma',          # v0.31/v0.32: idioma e tradução t()
    'core.estado',
    'core.departamentos',
    'core.exemplo',
    'core.persistencia',
    'core.regras',
    'core.seguranca',
    'core.rede',
    'ui.componentes',
    'ui.usabilidade',
    'ui.busca',
    'ui.dialogos.vaga_candidato',
    'ui.dialogos.entrevistas',
    'ui.dialogos.proposta',
    'paginas.inicio',
    'paginas.analises',
    'paginas.acessos',
    'ui.dialogos.acoes',
    'paginas.geral',
    'paginas.vaga',
    'paginas.solicitacoes',
    'paginas.ats',
    'paginas.candidatos',
    'paginas.ficha_candidato',
    'paginas.entrevistas',
    'paginas.aprovacoes',
    'paginas.relatorios',
    'paginas.cadastros',
    'paginas.login',
    'core.inicializacao',
]


def _carregar():
    ns, mods = {}, []
    for nome in MODULOS:
        if nome in sys.modules:  # já carregado (ex.: segunda importação do __mp_main__)
            mods.append(sys.modules[nome])
            continue
        arq = BASE / (nome.replace('.', '/') + '.py')
        spec = importlib.util.spec_from_file_location(nome, arq)
        mod = importlib.util.module_from_spec(spec)
        mod.__dict__.update(ns)
        sys.modules[nome] = mod
        spec.loader.exec_module(mod)
        ns.update({k: v for k, v in mod.__dict__.items() if not (k.startswith('__') and k.endswith('__'))})
        mods.append(mod)
    for mod in mods:
        mod.__dict__.update(ns)
    return ns


_ns = _carregar()
globals().update({k: v for k, v in _ns.items() if k not in globals()})
if __name__ in {'__main__', '__mp_main__'}:
    iniciar_dados()
    ui.run(**opcoes_servidor())   # host, porta, cookie seguro e proxy vêm de core/rede.py 