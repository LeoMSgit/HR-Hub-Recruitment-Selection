"""Listas configuráveis (v0.27): motivos da vaga, tipos de entrevista e rótulos do checklist.

Parte da Central de RH (modular). Os nomes dos outros módulos (funções, constantes, dados em memória)
são compartilhados pelo carregador do main.py — por isso aparecem aqui sem import.

As listas reais (MOTIVOS, TIPOS_ENT, CHECK) continuam sendo as mesmas usadas pelos formulários: este módulo
só as ALTERA NO LUGAR (nunca reatribui), então todos os módulos enxergam a mudança na hora.
Cada lista é guardada como JSON na tabela parametros (valor vazio = padrão do código).
O que NÃO é configurável de propósito: etapas do processo e colunas do quadro — as regras dependem delas.
"""
# flake8: noqa: F821
import json
import re

from nicegui import app

# max_chars: limite do banco (vagas.motivo = 40, entrevistas.tipo = 60). O checklist não é gravado como texto.
LISTAS_CFG = {
    'motivos': dict(chave='lista_motivos', titulo='Motivos da vaga', alvo=MOTIVOS, max_chars=40, minimo=1, maximo=20,
                    tamanho_fixo=False, onde='Solicitação de vaga → campo Motivo'),
    'tipos': dict(chave='lista_tipos_entrevista', titulo='Tipos de entrevista', alvo=TIPOS_ENT, max_chars=60, minimo=1, maximo=20,
                  tamanho_fixo=False, onde='Agendar entrevista → campo Tipo'),
    'checklist': dict(chave='lista_checklist', titulo='Itens do checklist da vaga', alvo=CHECK, max_chars=60, minimo=5, maximo=5,
                      tamanho_fixo=True, onde='Painel e página da vaga → Preparação da abertura'),
}
LISTAS_PADRAO = {nome: list(cfg['alvo']) for nome, cfg in LISTAS_CFG.items()}  # os valores originais do código


def _limpar(texto):
    return re.sub(r'\s+', ' ', str(texto or '')).strip()


def erro_item(nome, texto, existentes, ignorar=None):
    """Mensagem de erro para um item (ou None). `ignorar`: posição do próprio item ao renomear."""
    cfg = LISTAS_CFG[nome]
    t = _limpar(texto)
    if len(t) < 2:
        return 'Informe ao menos 2 caracteres'
    if len(t) > cfg['max_chars']:
        return f"Máximo de {cfg['max_chars']} caracteres (tem {len(t)})"
    if any(i != ignorar and _limpar(x).casefold() == t.casefold() for i, x in enumerate(existentes)):
        return 'Já existe um item com este texto'
    return None


def normalizar(nome, valores):
    """Devolve a lista limpa se for válida; None se não for (tipo errado, tamanho, texto inválido ou repetido)."""
    cfg = LISTAS_CFG[nome]
    if not isinstance(valores, list) or not all(isinstance(x, str) for x in valores):
        return None
    limpos = [_limpar(x) for x in valores]
    if not cfg['minimo'] <= len(limpos) <= cfg['maximo']:
        return None
    if cfg['tamanho_fixo'] and len(limpos) != len(LISTAS_PADRAO[nome]):
        return None
    if any(erro_item(nome, t, limpos, ignorar=i) for i, t in enumerate(limpos)):
        return None
    return limpos


def aplicar_lista(nome, valores):
    LISTAS_CFG[nome]['alvo'][:] = valores  # no lugar: os outros módulos enxergam a mesma lista


def carregar_listas():
    """Lê as listas salvas em PARAM e aplica. Ausente/vazio = padrão. Inválido = padrão (e avisa no terminal)."""
    problemas = []
    for nome, cfg in LISTAS_CFG.items():
        bruto = str(PARAM.get(cfg['chave']) or '').strip()
        valores = None
        if bruto:
            try:
                valores = normalizar(nome, json.loads(bruto))
            except ValueError:
                valores = None
            if valores is None:
                problemas.append(nome)
        aplicar_lista(nome, valores or LISTAS_PADRAO[nome])
    if problemas:
        print('Listas configuráveis: valor salvo inválido, usando o padrão para:', ', '.join(problemas))
    return problemas


def salvar_lista(nome, valores):
    """Grava no MySQL e SÓ DEPOIS muda a memória (se o banco falhar, nada muda). valores=None restaura o padrão.
    Levanta ValueError se a lista for inválida; erros do banco sobem como vieram."""
    cfg = LISTAS_CFG[nome]
    if valores is None:
        db.salvar_parametros({cfg['chave']: ''})
        PARAM[cfg['chave']] = ''
        aplicar_lista(nome, LISTAS_PADRAO[nome])
        return list(LISTAS_PADRAO[nome])
    limpos = normalizar(nome, valores)
    if limpos is None:
        raise ValueError('Lista inválida: confira a quantidade de itens, o tamanho dos textos e se há itens repetidos.')
    texto = json.dumps(limpos, ensure_ascii=False)
    db.salvar_parametros({cfg['chave']: texto})
    PARAM[cfg['chave']] = texto
    aplicar_lista(nome, limpos)
    return limpos


def uso_do_item(nome, valor):
    """Quantos registros existentes usam o valor (só motivos e tipos são gravados como texto)."""
    if nome == 'motivos':
        return sum(1 for v in VAGAS if (v.get('motivo') or '') == valor)
    if nome == 'tipos':
        return sum(1 for e in ENTREVISTAS if (e.get('tipo') or '') == valor)
    return 0


def _registrar_menu():
    """Coloca 'Listas configuráveis' no menu, em Administração, logo depois de 'Registro de acessos'."""
    if any(m[0] == 'listas' for m in MENU):
        return
    pos = next((i for i, m in enumerate(MENU) if m[0] == 'acessos'), None)
    if pos is None:
        pos = next((i for i, m in enumerate(MENU) if m[0] == 'cadastros'), len(MENU) - 1)
    MENU.insert(pos + 1, ('listas', 'tune', 'Listas configuráveis', '/listas', None))
    ROTULO['listas'] = 'Listas configuráveis'


_registrar_menu()
app.on_startup(carregar_listas)  # roda depois de iniciar_dados(), quando PARAM já foi carregado do MySQL
