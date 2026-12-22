"""Confere se a estrutura modular (v0.23) tem exatamente o mesmo código do central_rh_v22.py.

Uso:  python verificar_modulos.py  [caminho do central_rh_v22.py]
Compara, comando por comando (AST), todo o código de nível superior. As únicas diferenças
esperadas são os 2 caminhos de arquivo (pasta de anexos e segredo da sessão), que agora usam BASE_DIR.
"""
import ast
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
ORIG = Path(sys.argv[1]) if len(sys.argv) > 1 else BASE / 'central_rh_v22.py'
if not ORIG.exists():
    sys.exit(f'Não encontrei {ORIG}. Informe o caminho: python verificar_modulos.py C:\\...\\central_rh_v22.py')
sys.path.insert(0, str(BASE))
import importlib.util
spec = importlib.util.spec_from_file_location('_lista', BASE / 'main.py')
fonte_main = (BASE / 'main.py').read_text(encoding='utf-8')
MODULOS = ast.literal_eval(fonte_main.split('MODULOS = ', 1)[1].split(']', 1)[0] + ']')

ESPERADAS = {"Path(os.environ.get('RH_ANEXOS') or Path(__file__).with_name('anexos'))",
             "Path(__file__).with_name('.segredo_sessao')"}


def cmds(arvore):
    for n in arvore.body:
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            continue
        if isinstance(n, ast.Expr) and isinstance(getattr(n, 'value', None), ast.Constant) and isinstance(n.value.value, str):
            continue  # docstrings
        if isinstance(n, ast.If) and 'main' in ast.unparse(n.test):
            continue  # bloco de execução (fica no main.py)
        if ast.unparse(n).startswith('BASE_DIR = '):
            continue
        yield ast.unparse(n)


orig = list(cmds(ast.parse(ORIG.read_text(encoding='utf-8'))))
novo = []
for m in MODULOS:
    novo += list(cmds(ast.parse((BASE / (m.replace('.', '/') + '.py')).read_text(encoding='utf-8'))))
dif = [(a, b) for a, b in zip(orig, novo) if a != b]
ok_dif = all(any(e in a for e in ESPERADAS) and 'BASE_DIR' in b for a, b in dif)
print(f'Comandos de nível superior: original {len(orig)} | modular {len(novo)}')
print(f'Diferenças: {len(dif)} (esperadas: 2, caminhos de arquivo)')
if len(orig) == len(novo) and len(dif) == 2 and ok_dif:
    print('OK — o código é o mesmo da v22, só redistribuído.')
else:
    for a, b in dif:
        if not (any(e in a for e in ESPERADAS)):
            print('\n--- original:\n', a[:400], '\n--- modular:\n', b[:400])
    sys.exit('ATENÇÃO: há diferenças inesperadas.')
