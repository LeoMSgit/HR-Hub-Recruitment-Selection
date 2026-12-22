"""Lista os textos marcados com t('...') que ainda não têm tradução em traducoes/en.py.

Uso (na pasta do projeto, com o .venv ativo):   python verificar_traducoes.py
"""
import ast
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from traducoes.en import EN  # noqa: E402

IGNORAR = {'.venv', 'migrations', 'tests', '__pycache__'}
faltando, usados, constantes = {}, set(), set()
for arq in sorted(BASE.rglob('*.py')):
    if IGNORAR & set(arq.relative_to(BASE).parts) or arq.name in ('central_rh_v22.py', 'verificar_traducoes.py'):
        continue
    arvore = ast.parse(arq.read_text(encoding='utf-8'))
    for no in ast.walk(arvore):
        if isinstance(no, ast.Constant) and isinstance(no.value, str):
            constantes.update([no.value, *no.value.split(' | ')])
        if (isinstance(no, ast.Call) and isinstance(no.func, ast.Name) and no.func.id == 't' and no.args
                and isinstance(no.args[0], ast.Constant) and isinstance(no.args[0].value, str)):
            txt = no.args[0].value
            usados.add(txt)
            if txt not in EN:
                faltando.setdefault(txt, []).append(f'{arq.relative_to(BASE)}:{no.lineno}')
print(f'Textos com t(): {len(usados)}  |  traduzidos: {len(usados) - len(faltando)}  |  faltando: {len(faltando)}')
for txt, onde in faltando.items():
    print(f'  {txt!r}   <- {onde[0]}' + (f' (+{len(onde) - 1})' if len(onde) > 1 else ''))
sobrando = sorted(set(EN) - usados - constantes)  # rótulos de menu/título são traduzidos via variável
if sobrando:
    print(f'\nTraduções sem uso no código (podem ser apagadas): {len(sobrando)}')
    for txt in sobrando:
        print(f'  {txt!r}')
