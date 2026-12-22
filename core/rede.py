"""Rede e acesso remoto (v0.29): endereço e porta do servidor, cookie seguro e bloqueio de login por IP.

Parte da Central de RH (modular). Os nomes dos outros módulos (funções, constantes, dados em memória)
são compartilhados pelo carregador do main.py — por isso aparecem aqui sem import.

Tudo é controlado por variáveis de ambiente. SEM nenhuma variável, o comportamento é o de antes:
só o próprio computador acessa (127.0.0.1:8080), cookie comum.
  RH_HOST    endereço em que o portal escuta. Padrão 127.0.0.1. Com proxy HTTPS (Caddy/IIS) no mesmo computador,
             deixe 127.0.0.1: só o proxy chega ao portal. Use 0.0.0.0 só para teste na rede, SEM dados reais.
  RH_PORT    porta (1 a 65535). Padrão 8080.
  RH_HTTPS   1 quando o acesso dos usuários é por HTTPS (proxy). Marca o cookie da sessão como "secure".
             NÃO ligue sem HTTPS: o navegador descarta o cookie e o login deixa de funcionar.
IP real: o servidor (uvicorn) aceita o cabeçalho X-Forwarded-For SOMENTE de 127.0.0.1 (o proxy local).
Por isso o Registro de acessos passa a mostrar o IP de quem acessou, e quem chega de fora não consegue forjá-lo.
"""
# flake8: noqa: F821
import ipaddress
import os
import time

from nicegui import ui

LOOPBACK = {'127.0.0.1', 'localhost', '::1'}
MAX_FALHAS_IP, JANELA_IP_SEG, BLOQUEIO_IP_SEG = 20, 300, 300   # 20 falhas em 5 min => IP bloqueado por 5 min
MAX_IPS_MEMORIA = 5000
FALHAS_IP = {}  # ip -> dict(ts=[instantes das falhas recentes], ate=instante do fim do bloqueio)


def _env_ligado(nome):
    return os.environ.get(nome, '').strip().lower() in ('1', 'true', 'sim', 'yes', 'on')


def config_rede():
    """Lê e valida RH_HOST, RH_PORT e RH_HTTPS. Valor inválido não derruba o portal: usa o padrão e avisa."""
    avisos = []
    host = (os.environ.get('RH_HOST') or '127.0.0.1').strip()
    if host not in LOOPBACK:
        try:
            ipaddress.ip_address(host)
        except ValueError:
            avisos.append(f'RH_HOST inválido ({host!r}): use um endereço IP (ex.: 127.0.0.1 ou 0.0.0.0). Usando 127.0.0.1.')
            host = '127.0.0.1'
    bruto = (os.environ.get('RH_PORT') or '8080').strip()
    try:
        porta = int(bruto)
    except ValueError:
        porta = 0
    if not 1 <= porta <= 65535:
        avisos.append(f'RH_PORT inválida ({bruto!r}): usando 8080.')
        porta = 8080
    https = _env_ligado('RH_HTTPS')
    exposto = host not in LOOPBACK
    if exposto and not https:
        avisos.append(f'O portal está escutando na rede ({host}:{porta}) SEM HTTPS: senhas e dados trafegam sem criptografia. '
                      'Use só para teste, com dados fictícios, ou ponha um proxy HTTPS na frente.')
    if https and exposto:
        avisos.append('RH_HTTPS ligado com o portal exposto na rede: os usuários devem acessar pelo proxy HTTPS, nunca direto pela porta do portal.')
    return dict(host=host, porta=porta, https=https, exposto=exposto, avisos=avisos)


def opcoes_servidor():
    """Argumentos do ui.run. Em main.py:  ui.run(**opcoes_servidor())"""
    cfg = config_rede()
    for a in cfg['avisos']:
        print('Rede:', a)
    print(f"Rede: escutando em {cfg['host']}:{cfg['porta']} • cookie seguro: {'sim' if cfg['https'] else 'não'}")
    return dict(host=cfg['host'], port=cfg['porta'], title='Central de RH', reload=False, show=False, favicon='\U0001F465',
                storage_secret=segredo_sessao(),
                session_middleware_kwargs=dict(https_only=cfg['https'], same_site='lax'),
                proxy_headers=True, forwarded_allow_ips='127.0.0.1')   # fixo: ignora a variável FORWARDED_ALLOW_IPS


def ip_cliente():
    """IP de quem está usando o portal ('' se não der para saber). Atrás do proxy local, já é o IP real."""
    try:
        return ui.context.client.request.client.host or ''
    except Exception:  # noqa: BLE001 — fora de uma requisição
        return ''


# ---------------------------------------------------------------------
# Bloqueio de login por IP (complementa o bloqueio por e-mail)
# ---------------------------------------------------------------------
def _ip_controlavel(ip):
    """Loopback não é limitado: se o proxy não repassasse o IP real, todos pareceriam 127.0.0.1 e um atacante bloquearia todo mundo."""
    return bool(ip) and ip not in LOOPBACK


def _limpar_ips(agora):
    for ip in [i for i, e in FALHAS_IP.items() if e['ate'] <= agora and not any(agora - t < JANELA_IP_SEG for t in e['ts'])]:
        del FALHAS_IP[ip]
    if len(FALHAS_IP) > MAX_IPS_MEMORIA:        # defesa contra encher a memória com IPs diferentes
        for ip in sorted(FALHAS_IP, key=lambda i: FALHAS_IP[i]['ate'])[:len(FALHAS_IP) - MAX_IPS_MEMORIA]:
            del FALHAS_IP[ip]


def ip_bloqueado(ip, agora=None):
    """Segundos restantes de bloqueio do IP (0 = liberado)."""
    if not _ip_controlavel(ip):
        return 0
    agora = time.time() if agora is None else agora
    e = FALHAS_IP.get(ip)
    return max(0, int(e['ate'] - agora) + 1) if e and e['ate'] > agora else 0


def registrar_falha_ip(ip, agora=None):
    """Conta uma falha de login do IP. Retorna True se esta falha fez o IP ser bloqueado."""
    if not _ip_controlavel(ip):
        return False
    agora = time.time() if agora is None else agora
    _limpar_ips(agora)
    e = FALHAS_IP.setdefault(ip, dict(ts=[], ate=0))
    if e['ate'] > agora:
        return False
    e['ts'] = [t for t in e['ts'] if agora - t < JANELA_IP_SEG] + [agora]
    if len(e['ts']) >= MAX_FALHAS_IP:
        e['ate'], e['ts'] = agora + BLOQUEIO_IP_SEG, []
        return True
    return False
