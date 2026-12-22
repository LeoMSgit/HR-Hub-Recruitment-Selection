"""Integração com Microsoft Teams (calendário do Outlook) e Bookings via Microsoft Graph (v0.28).

Fica DESLIGADA até o administrador configurar. Visão geral:
  - O organizador das reuniões precisa ser uma conta com CAIXA DE CORREIO e calendário (usuário, conta de serviço
    ou caixa compartilhada). Uma lista de distribuição NÃO serve: ela não tem calendário. A lista pode entrar
    como convidada em cópia (opcional).
  - Permissão: de APLICATIVO, concedida pelo RBAC para aplicativos do Exchange Online, restrita à caixa do organizador
    (substitui as antigas Application Access Policies). NÃO conceda Calendars.ReadWrite no Entra ID: essa permissão vale
    para todas as caixas e se soma ao RBAC, anulando a restrição.
  - O segredo do aplicativo fica só na variável de ambiente GRAPH_CLIENT_SECRET (nunca no banco).
Usa só a biblioteca padrão do Python (urllib).
"""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

GRAPH = 'https://graph.microsoft.com/v1.0'
LOGIN = 'https://login.microsoftonline.com'
FUSO = 'E. South America Standard Time'  # São Paulo (nome de fuso do Windows, aceito pelo Graph)
TENTATIVAS = 3          # tentativas por chamada em erros temporários (429, 503, 504)
ESPERA_MAX = 20         # espera máxima (s) entre tentativas, mesmo que o servidor peça mais
_GUID = re.compile(r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$')
_EMAIL = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


class ErroGraph(Exception):
    """Erro de uma chamada ao Graph/Entra. `status` = HTTP, `codigo` = código do erro (se houver)."""

    def __init__(self, mensagem, status=0, codigo=''):
        super().__init__(mensagem)
        self.status, self.codigo = status, codigo or ''


def _extrair_erro(corpo):
    """(codigo, mensagem) a partir do corpo de erro do Graph ou do Entra ID. Nunca devolve o corpo inteiro."""
    try:
        d = json.loads(corpo)
    except (ValueError, TypeError):
        return '', str(corpo or '')[:200]
    if isinstance(d.get('error'), dict):
        return str(d['error'].get('code') or ''), str(d['error'].get('message') or '')[:300]
    return str(d.get('error') or ''), str(d.get('error_description') or '')[:300]


def _req(metodo, url, token=None, dados=None, form=None, _dormir=time.sleep):
    cab = {'Accept': 'application/json'}
    corpo = None
    if token:
        cab['Authorization'] = f'Bearer {token}'
    if form is not None:
        corpo = urllib.parse.urlencode(form).encode()
        cab['Content-Type'] = 'application/x-www-form-urlencoded'
    elif dados is not None:
        corpo = json.dumps(dados).encode('utf-8')
        cab['Content-Type'] = 'application/json'
    for tentativa in range(1, TENTATIVAS + 1):
        req = urllib.request.Request(url, data=corpo, headers=cab, method=metodo)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                txt = r.read().decode('utf-8') or '{}'
                return json.loads(txt) if txt.strip() else {}
        except urllib.error.HTTPError as e:
            texto = e.read().decode('utf-8', 'replace')
            codigo, msg = _extrair_erro(texto)
            if e.code in (429, 503, 504) and tentativa < TENTATIVAS:
                try:
                    espera = float(e.headers.get('Retry-After') or 2 * tentativa)
                except (TypeError, ValueError):
                    espera = 2 * tentativa
                _dormir(min(max(espera, 0), ESPERA_MAX))
                continue
            raise ErroGraph(f'{metodo} {url.split("?")[0]} → HTTP {e.code}: {codigo} {msg}'.strip(), e.code, codigo) from None
        except urllib.error.URLError as e:
            if tentativa < TENTATIVAS:
                _dormir(2 * tentativa)
                continue
            raise ErroGraph(f'Sem conexão com {urllib.parse.urlparse(url).netloc}: {e.reason}', 0, 'sem_conexao') from None


# ---------------------------------------------------------------- token (com cache)
_CACHE = {}


def obter_token(tenant_id, client_id, segredo):
    r = _req('POST', f'{LOGIN}/{tenant_id}/oauth2/v2.0/token',
             form=dict(client_id=client_id, client_secret=segredo, grant_type='client_credentials',
                       scope='https://graph.microsoft.com/.default'))
    if 'access_token' not in r:
        raise ErroGraph('Token não recebido.', 0, 'sem_token')
    obter_token.ultimo_expira = time.time() + int(r.get('expires_in') or 3000)
    return r['access_token']


def obter_token_cache(tenant_id, client_id, segredo):
    """Reaproveita o token enquanto ele vale (margem de 5 min). A chave inclui o segredo: trocar o segredo invalida o cache."""
    chave = (tenant_id, client_id, hash(segredo))
    item = _CACHE.get(chave)
    if item and item[1] - 300 > time.time():
        return item[0]
    token = obter_token(tenant_id, client_id, segredo)
    _CACHE[chave] = (token, obter_token.ultimo_expira)
    return token


def limpar_cache():
    _CACHE.clear()


# ---------------------------------------------------------------- mensagens em português
def traduzir_erro(erro):
    """Mensagem curta, em português, com a ação provável. Aceita ErroGraph ou qualquer exceção."""
    if not isinstance(erro, ErroGraph):
        return str(erro)[:300]
    c, s, t = erro.codigo, erro.status, str(erro)
    if 'AADSTS7000215' in t or 'AADSTS7000222' in t:
        return 'Segredo do aplicativo inválido ou vencido. Gere um novo segredo no Entra ID e atualize GRAPH_CLIENT_SECRET.'
    if 'AADSTS700016' in t:
        return 'Client ID não encontrado neste tenant. Confira o Client ID e o Tenant ID.'
    if 'AADSTS90002' in t or 'AADSTS900023' in t:
        return 'Tenant ID não encontrado. Confira o Tenant ID.'
    if c == 'sem_conexao':
        return 'Sem conexão com a Microsoft. Verifique a internet, o proxy e o firewall do servidor.'
    if s == 401:
        return 'Não autorizado (401). O token foi recusado: confira Tenant ID, Client ID e segredo.'
    if s == 403 or c in ('ErrorAccessDenied', 'Authorization_RequestDenied', 'AccessDenied'):
        return ('Acesso negado (403). O aplicativo não tem permissão para esta caixa. O administrador precisa conceder '
                'Application Calendars.ReadWrite por RBAC para aplicativos, restrito à caixa do organizador '
                '(a regra pode levar de 30 minutos a 2 horas para valer).')
    if s == 404 or c in ('ErrorInvalidUser', 'MailboxNotEnabledForRESTAPI', 'ResourceNotFound', 'ErrorItemNotFound'):
        if c == 'ErrorItemNotFound':
            return 'Evento não encontrado: ele foi apagado ou alterado direto no Outlook.'
        return ('Caixa não encontrada. O organizador precisa ser um usuário ou caixa compartilhada com calendário; '
                'listas de distribuição e grupos não têm calendário.')
    if s == 429:
        return 'A Microsoft pediu para reduzir o ritmo (429). A fila tenta de novo automaticamente.'
    if s in (500, 502, 503, 504):
        return f'Serviço da Microsoft indisponível ({s}). A fila tenta de novo automaticamente.'
    if s == 400:
        return f'Pedido recusado pela Microsoft (400): {t.split(":", 2)[-1].strip()[:200]}'
    return t[:300]


# ---------------------------------------------------------------- Teams (evento no calendário do organizador)
def _quando(iso):
    return {'dateTime': iso, 'timeZone': FUSO}


def _participante(p):
    """p = (nome, e-mail) ou (nome, e-mail, tipo). tipo: 'required' (padrão) ou 'optional' (lista do RH em cópia)."""
    nome, email = p[0], p[1]
    tipo = p[2] if len(p) > 2 else 'required'
    return {'emailAddress': {'address': email, 'name': nome or email}, 'type': tipo}


def _evento(info):
    ev = {
        'subject': info['assunto'],
        'body': {'contentType': 'HTML', 'content': info.get('descricao_html', '')},
        'start': _quando(info['inicio']), 'end': _quando(info['fim']),
        'attendees': [_participante(p) for p in info.get('participantes', []) if p[1]],
        'allowNewTimeProposals': False,
    }
    if info.get('online', True):
        ev.update(isOnlineMeeting=True, onlineMeetingProvider='teamsForBusiness')
    else:  # presencial: convite com endereço, sem sala online
        ev.update(isOnlineMeeting=False, location={'displayName': info.get('local') or 'Presencial'})
    return ev


def _u(org):
    return urllib.parse.quote(org)


def criar_evento(token, organizador, info):
    """Cria a reunião no calendário do organizador. Retorna (id_evento, link_para_entrar)."""
    r = _req('POST', f'{GRAPH}/users/{_u(organizador)}/events', token, _evento(info))
    return r.get('id', ''), ((r.get('onlineMeeting') or {}).get('joinUrl') or '')


def atualizar_evento(token, organizador, evento_id, info):
    dados = _evento(info)
    dados.pop('isOnlineMeeting', None)
    dados.pop('onlineMeetingProvider', None)
    _req('PATCH', f'{GRAPH}/users/{_u(organizador)}/events/{evento_id}', token, dados)


def cancelar_evento(token, organizador, evento_id, comentario='Entrevista cancelada.'):
    _req('POST', f'{GRAPH}/users/{_u(organizador)}/events/{evento_id}/cancel', token, {'comment': comentario})


RESPOSTAS = {'accepted': 'Aceitou', 'declined': 'Recusou', 'tentativelyAccepted': 'Talvez', 'notResponded': 'Sem resposta',
             'none': 'Sem resposta', 'organizer': 'Organizador'}


def ler_respostas(token, organizador, evento_id):
    """Situação dos convidados de um evento. Retorna dict(cancelado=bool, convidados=[dict(nome, email, resposta, tipo)])."""
    r = _req('GET', f'{GRAPH}/users/{_u(organizador)}/events/{evento_id}?$select=attendees,isCancelled', token)
    conv = []
    for a in r.get('attendees') or []:
        ea = a.get('emailAddress') or {}
        conv.append(dict(nome=ea.get('name') or '', email=ea.get('address') or '',
                         resposta=RESPOSTAS.get((a.get('status') or {}).get('response') or 'none', 'Sem resposta'),
                         tipo='opcional' if a.get('type') == 'optional' else 'obrigatório'))
    return dict(cancelado=bool(r.get('isCancelled')), convidados=conv)


# ---------------------------------------------------------------- diagnóstico ("Testar conexão")
def diagnosticar(tenant_id, client_id, segredo, organizador, copia='', testar_escrita=True, modo='teams'):
    """Roda as verificações em ordem e para na primeira falha que impede as seguintes.
    Retorna lista de dict(etapa, status, msg) com status 'ok', 'falha' ou 'aviso'. Não grava nada permanente:
    o evento de teste (sem convidados) é apagado em seguida."""
    passos = []

    def add(etapa, status, msg):
        passos.append(dict(etapa=etapa, status=status, msg=msg))
        return status != 'falha'

    # 1) configuração preenchida
    faltas = []
    if not _GUID.match((tenant_id or '').strip()):
        faltas.append('Tenant ID (formato de GUID)')
    if not _GUID.match((client_id or '').strip()):
        faltas.append('Client ID (formato de GUID)')
    if not segredo:
        faltas.append('variável de ambiente GRAPH_CLIENT_SECRET')
    if modo == 'teams' and not _EMAIL.match((organizador or '').strip()):
        faltas.append('e-mail do organizador')
    if not add('Configuração', 'falha' if faltas else 'ok', ('Faltando ou inválido: ' + ', '.join(faltas) + '.') if faltas else 'Campos preenchidos.'):
        return passos
    organizador = (organizador or '').strip()
    if copia and not _EMAIL.match(copia.strip()):
        add('Lista do RH em cópia', 'aviso', 'O e-mail da lista não parece válido; ela será ignorada nos convites.')
    elif copia:
        add('Lista do RH em cópia', 'aviso', f'{copia.strip()} entrará como convidada opcional. O app não consegue verificar se o endereço existe.')

    # 2) token
    try:
        token = obter_token(tenant_id.strip(), client_id.strip(), segredo)
        add('Autenticação', 'ok', 'Token obtido: tenant, Client ID e segredo conferem.')
    except ErroGraph as e:
        add('Autenticação', 'falha', traduzir_erro(e))
        return passos
    if modo != 'teams':
        add('Bookings', 'aviso', 'O teste de Bookings não está implementado: o Bookings está desabilitado no tenant e fica fora desta fase.')
        return passos

    # 3) calendário do organizador (prova que o endereço é uma caixa e que o aplicativo tem acesso a ela)
    try:
        cal = _req('GET', f'{GRAPH}/users/{_u(organizador)}/calendar?$select=name,canEdit', token)
        if cal.get('canEdit') is False:
            add('Calendário do organizador', 'falha', 'O aplicativo enxerga o calendário, mas sem permissão de edição.')
            return passos
        add('Calendário do organizador', 'ok', f"Acesso ao calendário “{cal.get('name') or 'Calendário'}” de {organizador}.")
    except ErroGraph as e:
        add('Calendário do organizador', 'falha', traduzir_erro(e))
        return passos

    # 4) escrita real: cria um evento de teste COM reunião do Teams, confere o link e apaga
    if not testar_escrita:
        add('Criação de reunião', 'aviso', 'Teste de escrita não executado.')
        return passos
    evento_id = ''
    try:
        agora = time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(time.time() + 3 * 86400))
        fim = time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(time.time() + 3 * 86400 + 900))
        evento_id, link = criar_evento(token, organizador, dict(assunto='Teste de conexão — Central de RH (pode ignorar)',
                                       inicio=agora, fim=fim, participantes=[], online=True))
        if link:
            add('Criação de reunião', 'ok', 'Evento de teste criado com reunião do Teams (link gerado).')
        else:
            add('Criação de reunião', 'falha',
                'O evento foi criado, mas sem link do Teams. A caixa do organizador provavelmente não tem licença do Teams '
                '(caixas compartilhadas precisam de licença). Use uma conta de serviço licenciada.')
    except ErroGraph as e:
        add('Criação de reunião', 'falha', traduzir_erro(e))
    finally:
        if evento_id:
            try:
                _req('DELETE', f'{GRAPH}/users/{_u(organizador)}/events/{evento_id}', token)
                add('Limpeza', 'ok', 'Evento de teste apagado do calendário.')
            except ErroGraph as e:
                add('Limpeza', 'aviso', 'Não foi possível apagar o evento de teste; apague manualmente no calendário do organizador. '
                    + traduzir_erro(e))
    return passos


# ---------------------------------------------------------------- Bookings (fora de uso enquanto estiver desabilitado)
def _agendamento(info, servico_id=None):
    online = info.get('online', True)
    d = {'startDateTime': _quando(info['inicio']), 'endDateTime': _quando(info['fim']),
         'isLocationOnline': online, 'serviceNotes': info.get('descricao_txt', '')}
    if not online:
        d['serviceLocation'] = {'displayName': info.get('local') or 'Presencial'}
    if servico_id:
        d['serviceId'] = servico_id
    cand_nome, cand_email = info.get('candidato', ('', ''))
    if cand_email:
        d['customers'] = [{'@odata.type': '#microsoft.graph.bookingCustomerInformation',
                           'name': cand_nome, 'emailAddress': cand_email}]
    return d


def criar_bookings(token, business_id, servico_id, info):
    r = _req('POST', f'{GRAPH}/solutions/bookingBusinesses/{urllib.parse.quote(business_id)}/appointments',
             token, _agendamento(info, servico_id))
    return r.get('id', ''), r.get('joinWebUrl') or ''


def atualizar_bookings(token, business_id, agendamento_id, info):
    _req('PATCH', f'{GRAPH}/solutions/bookingBusinesses/{urllib.parse.quote(business_id)}/appointments/{agendamento_id}',
         token, _agendamento(info))


def cancelar_bookings(token, business_id, agendamento_id, mensagem='Entrevista cancelada.'):
    _req('POST', f'{GRAPH}/solutions/bookingBusinesses/{urllib.parse.quote(business_id)}/appointments/{agendamento_id}/cancel',
         token, {'cancellationMessage': mensagem})
