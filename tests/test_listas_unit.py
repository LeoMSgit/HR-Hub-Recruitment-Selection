"""Testes da lógica de core/listas.py (sem interface)."""
import json
import types
from pathlib import Path

import pytest

NOVO = Path(__file__).resolve().parent.parent


def montar(param=None, falhar=None, vagas=None, entrevistas=None, menu=None):
    gravado = {}
    db = types.SimpleNamespace(GRAVADO=gravado)
    def salvar_parametros(v):
        if falhar:
            raise falhar
        gravado.update(v)
    db.salvar_parametros = salvar_parametros
    ns = dict(db=db, PARAM=dict(param or {}), VAGAS=vagas or [], ENTREVISTAS=entrevistas or [],
              MOTIVOS=['Aumento de quadro', 'Substituição', 'Nova posição', 'Temporária'],
              TIPOS_ENT=['Bate-papo com RH', 'Entrevista com gestor', 'Entrevista técnica', 'Entrevista final'],
              CHECK=['Requisição aprovada no Approvals', 'Descrição anexada', 'Perfil e remuneração validados', 'Alinhamento com o gestor', 'Vaga publicada'],
              MENU=menu if menu is not None else [('geral', 'home', 'Visão geral', '/', None), ('cadastros', 'manage_accounts', 'Cadastros', '/cadastros', 'ADM'),
                    ('acessos', 'policy', 'Registro de acessos', '/acessos', None)], ROTULO={})
    originais = {k: ns[k] for k in ('MOTIVOS', 'TIPOS_ENT', 'CHECK')}
    exec(compile((NOVO / 'core/listas.py').read_text(encoding='utf-8'), 'listas.py', 'exec'), ns)
    return ns, originais


def test_padroes_e_menu():
    ns, _ = montar()
    assert ns['LISTAS_PADRAO']['motivos'] == ['Aumento de quadro', 'Substituição', 'Nova posição', 'Temporária']
    assert len(ns['LISTAS_PADRAO']['checklist']) == 5
    chaves = [m[0] for m in ns['MENU']]
    assert chaves == ['geral', 'cadastros', 'acessos', 'listas']                 # logo depois de 'acessos'
    assert ns['ROTULO']['listas'] == 'Listas configuráveis'
    ns['_registrar_menu']()
    assert [m[0] for m in ns['MENU']].count('listas') == 1                       # idempotente


def test_menu_sem_acessos_cai_em_cadastros():
    menu = [('geral', 'h', 'G', '/', None), ('cadastros', 'm', 'C', '/c', None), ('relatorios', 'b', 'R', '/r', None)]
    ns, _ = montar(menu=menu)
    assert [m[0] for m in ns['MENU']] == ['geral', 'cadastros', 'listas', 'relatorios']


@pytest.mark.parametrize('texto,esperado', [
    ('', 'Informe ao menos 2 caracteres'), ('a', 'Informe ao menos 2 caracteres'), ('   ', 'Informe ao menos 2 caracteres'),
    ('x' * 41, 'Máximo de 40 caracteres (tem 41)'), ('x' * 40, None), ('  Reposição   de   quadro ', None),
    ('substituição', 'Já existe um item com este texto'), ('  SUBSTITUIÇÃO ', 'Já existe um item com este texto'),
    ('Substituicao', None),
])
def test_erro_item_motivos(texto, esperado):
    ns, _ = montar()
    assert ns['erro_item']('motivos', texto, ns['MOTIVOS']) == esperado


def test_erro_item_tipos_limite_60_e_renomear_proprio_item():
    ns, _ = montar()
    assert ns['erro_item']('tipos', 'y' * 60, ns['TIPOS_ENT']) is None
    assert 'Máximo de 60' in ns['erro_item']('tipos', 'y' * 61, ns['TIPOS_ENT'])
    # renomear: o próprio item não conta como repetido, mas outro conta
    assert ns['erro_item']('checklist', 'Vaga publicada', ns['CHECK'], ignorar=4) is None
    assert ns['erro_item']('checklist', 'vaga PUBLICADA', ns['CHECK'], ignorar=0) == 'Já existe um item com este texto'


@pytest.mark.parametrize('nome,valores,ok', [
    ('motivos', ['A1', 'B2'], True), ('motivos', [], False), ('motivos', 'texto', False), ('motivos', ['ok', 3], False),
    ('motivos', ['aa', 'AA'], False), ('motivos', ['aa'] * 1, True), ('motivos', [f'item {i}' for i in range(20)], True),
    ('motivos', [f'item {i}' for i in range(21)], False), ('motivos', ['x' * 41], False), ('motivos', ['a'], False),
    ('checklist', ['aa', 'bb', 'cc', 'dd', 'ee'], True), ('checklist', ['aa', 'bb', 'cc', 'dd'], False),
    ('checklist', ['aa', 'bb', 'cc', 'dd', 'ee', 'ff'], False), ('checklist', ['aa', 'bb', 'cc', 'dd', 'aa'], False),
    ('motivos', None, False), ('motivos', {'a': 1}, False),
])
def test_normalizar(nome, valores, ok):
    ns, _ = montar()
    r = ns['normalizar'](nome, valores)
    assert (r is not None) == ok


def test_normalizar_limpa_espacos():
    ns, _ = montar()
    assert ns['normalizar']('motivos', ['  Nova   vaga  ', 'Outra']) == ['Nova vaga', 'Outra']


def test_carregar_aplica_no_lugar_sem_trocar_o_objeto():
    param = {'lista_motivos': json.dumps(['Reposição', 'Expansão'], ensure_ascii=False)}
    ns, orig = montar(param)
    assert ns['carregar_listas']() == []
    assert ns['MOTIVOS'] == ['Reposição', 'Expansão']
    assert ns['MOTIVOS'] is orig['MOTIVOS']                 # mesmo objeto: os outros módulos enxergam a mudança
    assert ns['TIPOS_ENT'] == ns['LISTAS_PADRAO']['tipos']   # sem valor salvo = padrão


@pytest.mark.parametrize('bruto', ['{não é json', '"texto"', '[1, 2]', '["aa", "AA"]', json.dumps(['x' * 41]), '[]', '{"a": 1}'])
def test_carregar_valor_invalido_usa_padrao(bruto, capsys):
    ns, _ = montar({'lista_motivos': bruto})
    assert ns['carregar_listas']() == ['motivos']
    assert ns['MOTIVOS'] == ns['LISTAS_PADRAO']['motivos']
    assert 'inválido' in capsys.readouterr().out


def test_carregar_vazio_ou_none_e_padrao():
    ns, _ = montar({'lista_motivos': '', 'lista_tipos_entrevista': None, 'lista_checklist': '   '})
    assert ns['carregar_listas']() == []
    assert ns['MOTIVOS'] == ns['LISTAS_PADRAO']['motivos']


def test_carregar_checklist_com_4_itens_cai_no_padrao():
    ns, _ = montar({'lista_checklist': json.dumps(['a1', 'b2', 'c3', 'd4'])})
    assert ns['carregar_listas']() == ['checklist']
    assert len(ns['CHECK']) == 5 and ns['CHECK'] == ns['LISTAS_PADRAO']['checklist']


def test_salvar_grava_json_e_atualiza_memoria():
    ns, orig = montar()
    r = ns['salvar_lista']('motivos', ['Reposição', 'Expansão', '  Nova  área '])
    assert r == ['Reposição', 'Expansão', 'Nova área']
    assert json.loads(ns['db'].GRAVADO['lista_motivos']) == r
    assert ns['PARAM']['lista_motivos'] == ns['db'].GRAVADO['lista_motivos']
    assert ns['MOTIVOS'] == r and ns['MOTIVOS'] is orig['MOTIVOS']
    ns['carregar_listas']()                                  # reiniciar o app devolve o mesmo
    assert ns['MOTIVOS'] == r


def test_salvar_invalido_nao_grava_nem_muda_nada():
    ns, _ = montar()
    antes = list(ns['MOTIVOS'])
    for ruim in ([], ['aa', 'AA'], ['x' * 41], 'txt', ['ok']):
        if ruim == ['ok']:
            continue
        with pytest.raises(ValueError):
            ns['salvar_lista']('motivos', ruim)
    assert ns['db'].GRAVADO == {} and ns['MOTIVOS'] == antes and ns['PARAM'] == {}


def test_banco_falha_memoria_nao_muda():
    ns, _ = montar(falhar=RuntimeError('MySQL fora do ar'))
    antes = list(ns['MOTIVOS'])
    with pytest.raises(RuntimeError):
        ns['salvar_lista']('motivos', ['Novo motivo'])
    assert ns['MOTIVOS'] == antes and 'lista_motivos' not in ns['PARAM']
    with pytest.raises(RuntimeError):
        ns['salvar_lista']('motivos', None)                  # restaurar também não muda se o banco falhar
    assert ns['MOTIVOS'] == antes


def test_restaurar_padrao_grava_vazio():
    ns, _ = montar()
    ns['salvar_lista']('tipos', ['Só um tipo'])
    assert ns['TIPOS_ENT'] == ['Só um tipo']
    r = ns['salvar_lista']('tipos', None)
    assert r == ns['LISTAS_PADRAO']['tipos'] and ns['TIPOS_ENT'] == ns['LISTAS_PADRAO']['tipos']
    assert ns['db'].GRAVADO['lista_tipos_entrevista'] == '' and ns['PARAM']['lista_tipos_entrevista'] == ''


def test_checklist_so_aceita_5_itens():
    ns, _ = montar()
    with pytest.raises(ValueError):
        ns['salvar_lista']('checklist', ['a1', 'b2', 'c3'])
    r = ns['salvar_lista']('checklist', ['Aprovada', 'Descrição', 'Perfil', 'Gestor', 'Publicada'])
    assert ns['CHECK'] == r and len(ns['CHECK']) == 5


def test_uso_do_item():
    ns, _ = montar(vagas=[{'motivo': 'Substituição'}, {'motivo': 'Substituição'}, {'motivo': None}, {}],
                   entrevistas=[{'tipo': 'Entrevista final'}])
    assert ns['uso_do_item']('motivos', 'Substituição') == 2 and ns['uso_do_item']('motivos', 'Nova posição') == 0
    assert ns['uso_do_item']('tipos', 'Entrevista final') == 1 and ns['uso_do_item']('checklist', 'x') == 0


def test_lista_maxima_cabe_no_texto_do_banco():
    ns, _ = montar()
    cheia = [('Ç' * 38) + f'{i:02d}' for i in range(20)]                      # 20 itens de 40 caracteres acentuados
    r = ns['salvar_lista']('motivos', cheia)
    assert len(ns['db'].GRAVADO['lista_motivos']) < 3000 and len(r) == 20
