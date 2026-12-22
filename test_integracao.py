"""Testa integracao_ms.py contra um servidor Graph/Entra SIMULADO (127.0.0.1). Uso: python -m pytest -q test_integracao.py"""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import pytest

import integracao_ms as ms

TENANT = '11111111-1111-1111-1111-111111111111'
CLIENT = '22222222-2222-2222-2222-222222222222'
CAIXA = 'rh.entrevistas@mitsubishicorp.com'


class Estado:
    def __init__(self):
        self.reset()

    def reset(self):
        self.eventos, self.chamadas, self.excecoes = {}, [], {}   # excecoes: {(metodo, trecho_do_caminho): fila de (status, corpo, cabeçalhos)}
        self.segredo = 'segredo-ok'
        self.caixas = {CAIXA}               # caixas com calendário
        self.negadas = set()                # caixas fora do escopo (403)
        self.sem_teams = set()              # caixas sem licença do Teams
        self.tokens = 0
        self.seq = 0


E = Estado()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _resp(self, status, corpo=None, cab=None):
        b = json.dumps(corpo if corpo is not None else {}).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        for k, v in (cab or {}).items():
            self.send_header(k, v)
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _corpo(self):
        n = int(self.headers.get('Content-Length') or 0)
        return self.rfile.read(n).decode() if n else ''

    def _tratar(self, metodo):
        raw = self._corpo()
        caminho = urlparse(self.path).path
        E.chamadas.append((metodo, self.path, raw, self.headers.get('Authorization')))
        for (m, trecho), fila in list(E.excecoes.items()):
            if m == metodo and trecho in self.path and fila:
                st, corpo, cab = fila.pop(0)
                return self._resp(st, corpo, cab)
        if caminho.endswith('/oauth2/v2.0/token'):
            f = parse_qs(raw)
            if f.get('client_secret', [''])[0] != E.segredo:
                return self._resp(401, {'error': 'invalid_client', 'error_description': 'AADSTS7000215: Invalid client secret provided.'})
            E.tokens += 1
            return self._resp(200, {'access_token': f'tok{E.tokens}', 'expires_in': 3599})
        if self.headers.get('Authorization') in (None, ''):
            return self._resp(401, {'error': {'code': 'InvalidAuthenticationToken', 'message': 'sem token'}})
        partes = caminho.split('/')
        if '/users/' in caminho:
            i = partes.index('users')
            caixa = partes[i + 1].replace('%40', '@')
            if caixa in E.negadas:
                return self._resp(403, {'error': {'code': 'ErrorAccessDenied', 'message': 'Access is denied.'}})
            if caixa not in E.caixas:
                return self._resp(404, {'error': {'code': 'ErrorInvalidUser', 'message': 'The requested user is invalid.'}})
            resto = partes[i + 2:]
            if resto == ['calendar'] and metodo == 'GET':
                return self._resp(200, {'name': 'Calendário', 'canEdit': True})
            if resto == ['events'] and metodo == 'POST':
                corpo = json.loads(raw)
                E.seq += 1
                eid = f'EV{E.seq}'
                corpo['id'] = eid
                if corpo.get('isOnlineMeeting') and caixa not in E.sem_teams:
                    corpo['onlineMeeting'] = {'joinUrl': f'https://teams.microsoft.com/l/meetup-join/{eid}'}
                E.eventos[eid] = corpo
                return self._resp(201, corpo)
            if len(resto) >= 2 and resto[0] == 'events':
                eid = resto[1]
                if eid not in E.eventos:
                    return self._resp(404, {'error': {'code': 'ErrorItemNotFound', 'message': 'The specified object was not found.'}})
                if metodo == 'GET':
                    ev = E.eventos[eid]
                    return self._resp(200, {'attendees': [dict(a, status={'response': a.get('_r', 'none')}) for a in ev.get('attendees', [])],
                                            'isCancelled': ev.get('_cancelado', False)})
                if metodo == 'PATCH':
                    E.eventos[eid].update(json.loads(raw))
                    return self._resp(200, E.eventos[eid])
                if metodo == 'DELETE':
                    del E.eventos[eid]
                    return self._resp(204)
                if metodo == 'POST' and resto[2:] == ['cancel']:
                    E.eventos[eid]['_cancelado'] = True
                    return self._resp(202)
        return self._resp(404, {'error': {'code': 'ResourceNotFound', 'message': 'rota desconhecida'}})

    do_GET = lambda s: s._tratar('GET')
    do_POST = lambda s: s._tratar('POST')
    do_PATCH = lambda s: s._tratar('PATCH')
    do_DELETE = lambda s: s._tratar('DELETE')


@pytest.fixture(scope='module')
def servidor():
    srv = ThreadingHTTPServer(('127.0.0.1', 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    base = f'http://127.0.0.1:{srv.server_port}'
    ms.GRAPH, ms.LOGIN = base + '/v1.0', base
    yield base
    srv.shutdown()


@pytest.fixture(autouse=True)
def limpo(servidor, monkeypatch):
    E.reset()
    ms.limpar_cache()
    monkeypatch.setattr(ms.time, 'sleep', lambda s: None)   # sem esperas reais nas novas tentativas
    yield


INFO = dict(assunto='Entrevista — Candidato A', inicio='2026-12-22T10:00:00', fim='2026-12-22T10:30:00', descricao_html='<p>x</p>',
            participantes=[('Ana Entrevistadora', 'ana@mitsubishicorp.com'), ('Candidato A', 'cand@gmail.com'),
                           ('Lista RH', 'ml.mcb.hr@mitsubishicorp.com', 'optional')], online=True)


def test_token_e_cache():
    t1 = ms.obter_token_cache(TENANT, CLIENT, 'segredo-ok')
    t2 = ms.obter_token_cache(TENANT, CLIENT, 'segredo-ok')
    assert t1 == t2 and E.tokens == 1                      # segunda chamada reaproveita
    E.segredo = 'novo'
    ms.limpar_cache()
    assert ms.obter_token_cache(TENANT, CLIENT, 'novo') != t1 and E.tokens == 2
    with pytest.raises(ms.ErroGraph) as e:
        ms.obter_token(TENANT, CLIENT, 'segredo-errado')
    assert 'Segredo do aplicativo inválido' in ms.traduzir_erro(e.value)
    assert e.value.status == 401


def test_o_segredo_nunca_aparece_nas_mensagens_de_erro():
    with pytest.raises(ms.ErroGraph) as e:
        ms.obter_token(TENANT, CLIENT, 'SEGREDO-SECRETO-123')
    assert 'SEGREDO-SECRETO-123' not in str(e.value) and 'SEGREDO-SECRETO-123' not in ms.traduzir_erro(e.value)


def test_criar_evento_online_com_convidado_opcional():
    tok = ms.obter_token(TENANT, CLIENT, 'segredo-ok')
    eid, link = ms.criar_evento(tok, CAIXA, INFO)
    assert eid == 'EV1' and link.startswith('https://teams.microsoft.com/')
    ev = E.eventos['EV1']
    assert ev['isOnlineMeeting'] is True and ev['onlineMeetingProvider'] == 'teamsForBusiness'
    tipos = {a['emailAddress']['address']: a['type'] for a in ev['attendees']}
    assert tipos == {'ana@mitsubishicorp.com': 'required', 'cand@gmail.com': 'required', 'ml.mcb.hr@mitsubishicorp.com': 'optional'}
    assert ev['start'] == {'dateTime': '2026-12-22T10:00:00', 'timeZone': ms.FUSO}


def test_presencial_com_endereco_e_sem_sala_online():
    tok = ms.obter_token(TENANT, CLIENT, 'segredo-ok')
    eid, link = ms.criar_evento(tok, CAIXA, dict(INFO, online=False, local='Av. Paulista, 1000 — 5º andar'))
    ev = E.eventos[eid]
    assert ev['isOnlineMeeting'] is False and ev['location'] == {'displayName': 'Av. Paulista, 1000 — 5º andar'} and link == ''
    assert 'onlineMeetingProvider' not in ev


def test_atualizar_nao_reenvia_sala_online_e_cancelar():
    tok = ms.obter_token(TENANT, CLIENT, 'segredo-ok')
    eid, _ = ms.criar_evento(tok, CAIXA, INFO)
    ms.atualizar_evento(tok, CAIXA, eid, dict(INFO, inicio='2026-12-23T11:00:00', fim='2026-12-23T11:30:00'))
    corpo = json.loads([c for c in E.chamadas if c[0] == 'PATCH'][0][2])
    assert 'isOnlineMeeting' not in corpo and 'onlineMeetingProvider' not in corpo and corpo['start']['dateTime'] == '2026-12-23T11:00:00'
    ms.cancelar_evento(tok, CAIXA, eid)
    assert E.eventos[eid]['_cancelado'] is True


def test_ler_respostas_traduz_e_detecta_cancelamento():
    tok = ms.obter_token(TENANT, CLIENT, 'segredo-ok')
    eid, _ = ms.criar_evento(tok, CAIXA, INFO)
    for a, r in zip(E.eventos[eid]['attendees'], ['accepted', 'declined', 'notResponded']):
        a['_r'] = r
    r = ms.ler_respostas(tok, CAIXA, eid)
    assert r['cancelado'] is False
    assert [(c['email'], c['resposta'], c['tipo']) for c in r['convidados']] == [
        ('ana@mitsubishicorp.com', 'Aceitou', 'obrigatório'), ('cand@gmail.com', 'Recusou', 'obrigatório'),
        ('ml.mcb.hr@mitsubishicorp.com', 'Sem resposta', 'opcional')]
    ms.cancelar_evento(tok, CAIXA, eid)
    assert ms.ler_respostas(tok, CAIXA, eid)['cancelado'] is True
    with pytest.raises(ms.ErroGraph) as e:
        ms.ler_respostas(tok, CAIXA, 'NAO-EXISTE')
    assert 'Evento não encontrado' in ms.traduzir_erro(e.value)


def test_novas_tentativas_em_429_respeitando_retry_after_e_limite():
    tok = ms.obter_token(TENANT, CLIENT, 'segredo-ok')
    esperas = []
    E.excecoes[('POST', '/events')] = [(429, {'error': {'code': 'TooManyRequests', 'message': 'x'}}, {'Retry-After': '3'}),
                                       (503, {'error': {'code': 'ServiceUnavailable', 'message': 'x'}}, {})]
    r = ms._req('POST', f'{ms.GRAPH}/users/{CAIXA}/events', tok, ms._evento(INFO), _dormir=esperas.append)
    assert r['id'] and esperas == [3.0, 4]                  # 429 espera o Retry-After; 503 espera 2*tentativa
    # esgota as tentativas: 3 respostas 503 seguidas => erro com status 503
    E.excecoes[('POST', '/events')] = [(503, {}, {})] * 5
    with pytest.raises(ms.ErroGraph) as e:
        ms._req('POST', f'{ms.GRAPH}/users/{CAIXA}/events', tok, ms._evento(INFO), _dormir=lambda s: None)
    assert e.value.status == 503 and 'indisponível' in ms.traduzir_erro(e.value)
    assert sum(1 for c in E.chamadas if c[0] == 'POST' and '/events' in c[1]) == 3 + 3   # 1º cenário: 2 falhas + sucesso; 2º: 3 tentativas


def test_espera_limitada():
    tok = ms.obter_token(TENANT, CLIENT, 'segredo-ok')
    esperas = []
    E.excecoes[('GET', '/calendar')] = [(429, {}, {'Retry-After': '9999'})]
    ms._req('GET', f'{ms.GRAPH}/users/{CAIXA}/calendar', tok, _dormir=esperas.append)
    assert esperas == [ms.ESPERA_MAX]


def test_erro_400_nao_repete():
    tok = ms.obter_token(TENANT, CLIENT, 'segredo-ok')
    E.excecoes[('POST', '/events')] = [(400, {'error': {'code': 'ErrorInvalidRequest', 'message': 'campo inválido'}}, {})]
    with pytest.raises(ms.ErroGraph) as e:
        ms.criar_evento(tok, CAIXA, INFO)
    assert e.value.status == 400 and sum(1 for c in E.chamadas if c[0] == 'POST' and '/events' in c[1]) == 1


def test_sem_conexao(monkeypatch):
    monkeypatch.setattr(ms, 'GRAPH', 'http://127.0.0.1:9/v1.0')     # porta fechada
    with pytest.raises(ms.ErroGraph) as e:
        ms._req('GET', 'http://127.0.0.1:9/x', 'tok', _dormir=lambda s: None)
    assert e.value.codigo == 'sem_conexao' and 'Sem conexão' in ms.traduzir_erro(e.value)


# ------------------------------------------------------------------ diagnóstico
def passos(**kw):
    base = dict(tenant_id=TENANT, client_id=CLIENT, segredo='segredo-ok', organizador=CAIXA, copia='', testar_escrita=True)
    base.update(kw)
    return ms.diagnosticar(**base)


def resumo(p):
    return [(x['etapa'], x['status']) for x in p]


def test_diagnostico_tudo_certo_cria_e_apaga_o_evento_de_teste():
    p = passos(copia='ml.mcb.hr@mitsubishicorp.com')
    assert resumo(p) == [('Configuração', 'ok'), ('Lista do RH em cópia', 'aviso'), ('Autenticação', 'ok'), ('Calendário do organizador', 'ok'),
                         ('Criação de reunião', 'ok'), ('Limpeza', 'ok')]
    assert E.eventos == {}                                    # nada ficou no calendário
    metodos = [c[0] for c in E.chamadas if '/events' in c[1]]
    assert metodos == ['POST', 'DELETE']
    corpo = json.loads([c for c in E.chamadas if c[0] == 'POST' and '/events' in c[1]][0][2])
    assert corpo['attendees'] == []                           # o teste nunca convida ninguém


def test_diagnostico_configuracao_incompleta_nao_chama_a_microsoft():
    p = passos(tenant_id='abc', client_id='', segredo='', organizador='sem-arroba')
    assert resumo(p) == [('Configuração', 'falha')] and E.chamadas == []
    for esperado in ('Tenant ID', 'Client ID', 'GRAPH_CLIENT_SECRET', 'organizador'):
        assert esperado in p[0]['msg']


def test_diagnostico_segredo_errado_para_na_autenticacao():
    p = passos(segredo='errado')
    assert resumo(p) == [('Configuração', 'ok'), ('Autenticação', 'falha')] and 'Segredo do aplicativo inválido' in p[1]['msg']
    assert not any('/users/' in c[1] for c in E.chamadas)


def test_diagnostico_lista_de_distribuicao_como_organizador():
    p = passos(organizador='ml.mcb.hr@mitsubishicorp.com')           # não é caixa: o Graph responde 404 ErrorInvalidUser
    assert resumo(p)[-1] == ('Calendário do organizador', 'falha')
    assert 'listas de distribuição' in p[-1]['msg'] and 'não têm calendário' in p[-1]['msg']
    assert not any(c[0] == 'POST' and '/events' in c[1] for c in E.chamadas)   # não tenta criar nada


def test_diagnostico_sem_permissao_rbac():
    E.negadas.add(CAIXA)
    p = passos()
    assert resumo(p)[-1] == ('Calendário do organizador', 'falha') and 'RBAC' in p[-1]['msg'] and '2 horas' in p[-1]['msg']


def test_diagnostico_caixa_sem_licenca_do_teams_avisa_e_ainda_limpa():
    E.sem_teams.add(CAIXA)
    p = passos()
    assert ('Criação de reunião', 'falha') in resumo(p) and 'licença do Teams' in [x for x in p if x['etapa'] == 'Criação de reunião'][0]['msg']
    assert ('Limpeza', 'ok') in resumo(p) and E.eventos == {}


def test_diagnostico_falha_na_limpeza_vira_aviso_com_instrucao():
    E.excecoes[('DELETE', '/events/')] = [(403, {'error': {'code': 'ErrorAccessDenied', 'message': 'x'}}, {})]
    p = passos()
    limp = [x for x in p if x['etapa'] == 'Limpeza'][0]
    assert limp['status'] == 'aviso' and 'apague manualmente' in limp['msg']


def test_diagnostico_sem_escrita_e_modo_bookings():
    p = passos(testar_escrita=False)
    assert resumo(p)[-1] == ('Criação de reunião', 'aviso') and not any(c[0] == 'POST' and '/events' in c[1] for c in E.chamadas)
    p = passos(modo='bookings', organizador='')
    assert resumo(p)[-1][0] == 'Bookings' and p[-1]['status'] == 'aviso'


def test_diagnostico_lista_em_copia_invalida_e_ignorada():
    p = passos(copia='lista-sem-arroba')
    assert ('Lista do RH em cópia', 'aviso') in resumo(p) and 'ignorada' in [x for x in p if x['etapa'].startswith('Lista')][0]['msg']


def test_traduzir_erro_cobre_os_casos_principais():
    t = ms.traduzir_erro
    assert 'Client ID não encontrado' in t(ms.ErroGraph('AADSTS700016: x', 400))
    assert 'Tenant ID não encontrado' in t(ms.ErroGraph('AADSTS90002: x', 400))
    assert 'Acesso negado' in t(ms.ErroGraph('x', 403, 'ErrorAccessDenied'))
    assert 'Caixa não encontrada' in t(ms.ErroGraph('x', 404, 'ErrorInvalidUser'))
    assert 'Não autorizado' in t(ms.ErroGraph('x', 401))
    assert t(RuntimeError('qualquer coisa')) == 'qualquer coisa'


def test_bookings_continua_compativel():
    tok = 'tok'
    d = ms._agendamento(dict(INFO, online=False, local='Sala 3', candidato=('Cand', 'c@x.com')), 'SRV')
    assert d['isLocationOnline'] is False and d['serviceLocation'] == {'displayName': 'Sala 3'} and d['serviceId'] == 'SRV'
    assert d['customers'][0]['emailAddress'] == 'c@x.com'
