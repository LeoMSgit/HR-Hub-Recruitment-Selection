"""Cria (ou atualiza) o usuário mestre Developer.

Uso:  python criar_developer.py
A senha é digitada no terminal (não aparece na tela e não fica salva em arquivo).
Rode depois de "alembic upgrade head" (migração 0005).
"""
import getpass
import re
import sys

import db

EMAIL = 'ml.mcb-it@mitsubishicorp.com'
NOME = 'Developer'


def main():
    perfis, permissoes, matriz = [], [], {}
    usuarios, cargos = [], []
    try:
        db.carregar_acesso(perfis, permissoes, matriz)
        db.carregar_cadastros(usuarios, cargos)
    except Exception as erro:  # noqa: BLE001
        sys.exit(f'Erro ao ler o MySQL: {erro}')
    if not any(p['codigo'] == 'DEV' for p in perfis):
        sys.exit('Perfil DEV não encontrado. Rode antes: alembic upgrade head (migração 0005).')
    cargo = next((c for c in cargos if c['perfil_padrao'] == 'DEV'), None)
    if not cargo:
        sys.exit('Cargo Developer não encontrado. Rode antes: alembic upgrade head (migração 0005).')

    print(f'Usuário mestre: {NOME} <{EMAIL}>')
    s1 = getpass.getpass('Senha do Developer: ')
    s2 = getpass.getpass('Confirme a senha: ')
    if s1 != s2:
        sys.exit('As senhas não conferem. Nada foi alterado.')
    if len(s1) < 8 or not re.search(r'[A-Za-z]', s1) or not re.search(r'\d', s1):
        sys.exit('A senha precisa ter 8+ caracteres, com letras e números. Nada foi alterado.')

    existente = next((u for u in usuarios if u['email'] == EMAIL), None)
    dados = dict(existente or {}, nome=NOME, email=EMAIL, cargo_id=cargo['id'], departamento=None, perfil='DEV', ativo=True)
    uid = db.salvar_usuario(dados, senha=s1, trocar_senha=False)

    # validação: o login precisa funcionar com a senha digitada
    if db.autenticar(EMAIL, s1) != uid:
        sys.exit('ATENÇÃO: usuário gravado, mas o teste de login falhou. Me envie esta mensagem.')
    print(('Usuário atualizado' if existente else 'Usuário criado') + f' (id {uid}). Teste de login: OK.')


if __name__ == '__main__':
    main()
