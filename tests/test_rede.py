"""Testes de core/rede.py (config, opções do servidor e bloqueio por IP). Uso: python -m pytest -q tests/test_rede.py"""
import sys
import types
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent


def carregar(env=None, monkeypatch=None):
    for k in ('RH_HOST', 'RH_PORT', 'RH_HTTPS'):
        monkeypatch.delenv(k, raising=False)
    for k, v in (env or {}).items():
        monkeypatch.setenv(k, v)
    ns = {'segredo_sessao': lambda: 'segredo-teste'}
    exec(compile((RAIZ / 'core/rede.py').read_text(encoding='utf-8'), 'rede.py', 'exec'), ns)
    return ns


def test_padrao_e_o_comportamento_de_antes(monkeypatch):
    r = carregar({}, monkeypatch)
    cfg = r['config_rede']()
    assert (cfg['host'], cfg['porta'], cfg['https'], cfg['exposto'], cfg['avisos']) == ('127.0.0.1', 8080, False, False, [])
    o = r['opcoes_servidor']()
    assert o['host'] == '127.0.0.1' and o['port'] == 8080 and o['reload'] is False and o['show'] is False
    assert o['session_middleware_kwargs'] == {'https_only': False, 'same_site': 'lax'}
    assert o['proxy_headers'] is True and o['forwarded_allow_ips'] == '127.0.0.1' and o['storage_secret'] == 'segredo-teste'
    assert o['favicon'] == '👥' and o['title'] == 'Central de RH'


def test_com_proxy_https(monkeypatch):
    cfg = carregar({'RH_HTTPS': 'sim'}, monkeypatch)['config_rede']()
    assert cfg['https'] is True and cfg['exposto'] is False and cfg['avisos'] == []     # loopback + HTTPS: configuração esperada


@pytest.mark.parametrize('valor', ['1', 'true', 'TRUE', 'sim', 'Yes', 'on', ' 1 '])
def test_https_aceita_varias_formas(valor, monkeypatch):
    assert carregar({'RH_HTTPS': valor}, monkeypatch)['config_rede']()['https'] is True


@pytest.mark.parametrize('valor', ['', '0', 'nao', 'false', 'talvez'])
def test_https_desligado(valor, monkeypatch):
    assert carregar({'RH_HTTPS': valor}, monkeypatch)['config_rede']()['https'] is False


def test_exposto_sem_https_avisa(monkeypatch):
    cfg = carregar({'RH_HOST': '0.0.0.0', 'RH_PORT': '9000'}, monkeypatch)['config_rede']()
    assert cfg['exposto'] and cfg['porta'] == 9000 and any('SEM HTTPS' in a for a in cfg['avisos'])


def test_exposto_com_https_avisa_para_usar_o_proxy(monkeypatch):
    cfg = carregar({'RH_HOST': '10.0.0.5', 'RH_HTTPS': '1'}, monkeypatch)['config_rede']()
    assert any('pelo proxy HTTPS' in a for a in cfg['avisos']) and not any('SEM HTTPS' in a for a in cfg['avisos'])


@pytest.mark.parametrize('host', ['rh.empresa.local', '999.1.1.1', '127.0.0', 'abc'])
def test_host_invalido_volta_para_loopback(host, monkeypatch):
    cfg = carregar({'RH_HOST': host}, monkeypatch)['config_rede']()
    assert cfg['host'] == '127.0.0.1' and any('RH_HOST inválido' in a for a in cfg['avisos'])


@pytest.mark.parametrize('porta', ['0', '65536', '-1', 'abc', '80.5'])
def test_porta_invalida_volta_para_8080(porta, monkeypatch):
    cfg = carregar({'RH_PORT': porta}, monkeypatch)['config_rede']()
    assert cfg['porta'] == 8080 and any('RH_PORT inválida' in a for a in cfg['avisos'])


@pytest.mark.parametrize('host', ['::1', 'localhost', '::', '2001:db8::1'])
def test_hosts_validos(host, monkeypatch):
    assert carregar({'RH_HOST': host}, monkeypatch)['config_rede']()['host'] == host


def test_forwarded_allow_ips_nao_depende_da_variavel_de_ambiente(monkeypatch):
    monkeypatch.setenv('FORWARDED_ALLOW_IPS', '*')
    assert carregar({}, monkeypatch)['opcoes_servidor']()['forwarded_allow_ips'] == '127.0.0.1'


# ------------------------------------------------------------------ bloqueio por IP
IP = '10.44.130.77'


def test_bloqueia_na_20a_falha_e_libera_depois(monkeypatch):
    r = carregar({}, monkeypatch)
    t = 1000.0
    for i in range(19):
        assert r['registrar_falha_ip'](IP, t + i) is False and r['ip_bloqueado'](IP, t + i) == 0
    assert r['registrar_falha_ip'](IP, t + 19) is True                      # a 20ª bloqueia
    assert 299 <= r['ip_bloqueado'](IP, t + 19) <= 301
    assert r['ip_bloqueado'](IP, t + 19 + 299) >= 1
    assert r['ip_bloqueado'](IP, t + 19 + 301) == 0                         # passou 5 min
    assert r['registrar_falha_ip'](IP, t + 400) is False                    # contagem recomeça do zero


def test_janela_deslizante_falhas_antigas_nao_contam(monkeypatch):
    r = carregar({}, monkeypatch)
    for i in range(19):
        r['registrar_falha_ip'](IP, 0 + i)
    assert r['registrar_falha_ip'](IP, 400) is False                        # as 19 anteriores saíram da janela de 300 s
    assert r['ip_bloqueado'](IP, 400) == 0


def test_ips_sao_independentes(monkeypatch):
    r = carregar({}, monkeypatch)
    for i in range(20):
        r['registrar_falha_ip'](IP, 100 + i)
    assert r['ip_bloqueado'](IP, 120) > 0 and r['ip_bloqueado']('10.44.130.78', 120) == 0


@pytest.mark.parametrize('ip', ['', '127.0.0.1', '::1', 'localhost', None])
def test_loopback_e_desconhecido_nunca_sao_bloqueados(ip, monkeypatch):
    r = carregar({}, monkeypatch)
    for i in range(100):
        assert r['registrar_falha_ip'](ip, 10 + i) is False
    assert r['ip_bloqueado'](ip, 120) == 0 and r['FALHAS_IP'] == {}


def test_falhas_durante_o_bloqueio_nao_prorrogam(monkeypatch):
    r = carregar({}, monkeypatch)
    for i in range(20):
        r['registrar_falha_ip'](IP, 100 + i)
    ate = r['FALHAS_IP'][IP]['ate']
    assert r['registrar_falha_ip'](IP, 200) is False and r['FALHAS_IP'][IP]['ate'] == ate


def test_memoria_limitada_e_limpeza(monkeypatch):
    r = carregar({}, monkeypatch)
    r['MAX_IPS_MEMORIA'] = 50
    for i in range(500):
        r['registrar_falha_ip'](f'10.1.{i // 250}.{i % 250 + 1}', 100)
    assert len(r['FALHAS_IP']) <= 51
    r['FALHAS_IP'].clear()
    r['registrar_falha_ip'](IP, 100)
    r['registrar_falha_ip']('10.9.9.9', 10_000)                              # 10 000 s depois: o primeiro IP já expirou e é descartado
    assert IP not in r['FALHAS_IP']


def test_ip_cliente_fora_de_requisicao_devolve_vazio(monkeypatch):
    monkeypatch.setitem(sys.modules, 'nicegui', types.SimpleNamespace(ui=types.SimpleNamespace(context=types.SimpleNamespace(client=None))))
    r = carregar({}, monkeypatch)
    assert r['ip_cliente']() == ''
