from pathlib import Path
import pytest
from nicegui import ui
from nicegui.testing import user_simulation

MAIN = str(Path(__file__).with_name('harness_login.py'))


def ns():
    import sys
    return sys.modules['harness_login'].ns if 'harness_login' in sys.modules else None


def entrada(user, rotulo):
    return next(e for e in user.find(kind=ui.input).elements if e.props.get('label') == rotulo)


def tentar(user, email, senha):
    entrada(user, 'E-mail corporativo').set_value(email)
    entrada(user, 'Senha').set_value(senha)
    btn = next(e for e in user.find(kind=ui.button).elements if e.props.get('label') == 'Entrar')
    from nicegui.testing.user_interaction import UserInteraction
    UserInteraction(user, {btn}, None).click()


@pytest.mark.asyncio
async def test_bloqueio_por_ip_com_emails_diferentes():
    async with user_simulation(main_file=MAIN) as user:
        await user.open('/login')
        # o módulo carregado pelo harness fica em sys.modules sob o nome do arquivo executado
        import sys
        h = sys.modules['db']
        N = h.NS
        N['FALHAS'].clear(); N['FALHAS_IP'].clear(); N['ACESSOS'].clear()
        # 20 falhas, cada uma com um e-mail diferente (o bloqueio por e-mail sozinho não pega isso)
        for i in range(20):
            tentar(user, f'alvo{i}@x.com', 'errada')
        falhas = [a for a in N['ACESSOS'] if a[0] == 'login_falha']
        assert len(falhas) == 20 and 'IP bloqueado por 5 min' in falhas[-1][1] and not any('IP bloqueado' in f[1] for f in falhas[:-1])
        assert N['ip_bloqueado']('10.44.130.77') > 0
        # a 21ª tentativa, mesmo com a senha CERTA, é recusada antes de consultar o banco
        antes = len([c for c in h.CHAMADAS if c[0] == 'autenticar'])
        tentar(user, 'rh@x.com', 'Senha1234')
        await user.should_see('Muitas tentativas')
        assert len([c for c in h.CHAMADAS if c[0] == 'autenticar']) == antes
        assert N['ACESSOS'][-1][0] == 'login_bloqueado' and '(por IP)' in N['ACESSOS'][-1][1] and not any(a[0] == 'entrou' for a in N['ACESSOS'])
        # outro IP não é afetado e consegue entrar
        N['IP_ATUAL'][0] = '10.44.130.99'
        tentar(user, 'rh@x.com', 'Senha1234')
        assert N['ACESSOS'][-1][0] == 'entrou'


@pytest.mark.asyncio
async def test_bloqueio_por_email_continua_funcionando():
    async with user_simulation(main_file=MAIN) as user:
        await user.open('/login')
        import sys
        N = sys.modules['db'].NS
        N['FALHAS'].clear(); N['FALHAS_IP'].clear(); N['ACESSOS'].clear()
        for _ in range(5):
            tentar(user, 'rh@x.com', 'errada')
        assert 'conta bloqueada por 5 min' in [a for a in N['ACESSOS'] if a[0] == 'login_falha'][-1][1]
        tentar(user, 'rh@x.com', 'Senha1234')
        assert N['ACESSOS'][-1][0] == 'login_bloqueado' and '(por IP)' not in N['ACESSOS'][-1][1]
        assert N['ip_bloqueado']('10.44.130.77') == 0          # 5 falhas não bloqueiam o IP


@pytest.mark.asyncio
async def test_acesso_local_nao_e_limitado_por_ip_e_login_certo_funciona():
    async with user_simulation(main_file=MAIN) as user:
        await user.open('/login')
        import sys
        N = sys.modules['db'].NS
        N['FALHAS'].clear(); N['FALHAS_IP'].clear(); N['ACESSOS'].clear()
        N['IP_ATUAL'][0] = '127.0.0.1'
        for i in range(25):
            tentar(user, f'x{i}@x.com', 'errada')
        assert N['FALHAS_IP'] == {}                              # loopback não conta
        tentar(user, 'rh@x.com', 'Senha1234')
        assert N['ACESSOS'][-1][0] == 'entrou'
