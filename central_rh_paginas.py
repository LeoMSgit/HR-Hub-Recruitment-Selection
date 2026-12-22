"""Central de RH — as duas páginas originais em NiceGUI (Python puro, sem JS escrito à mão).

Página 1: Gestão de vagas  -> http://127.0.0.1:8080/
Página 2: Painel ATS       -> http://127.0.0.1:8080/ats

Dados ilustrativos em memória (protótipo visual). Não usa MySQL nesta versão.
Execute:  .\\.venv\\Scripts\\python.exe .\\central_rh_paginas.py
"""
from datetime import date
from nicegui import ui

# ---------------------------------------------------------------- estilo
CSS = '''
<style>
body{background:#f5f6fb;color:#1f1d3a;font-family:"Segoe UI",system-ui,sans-serif}
.card{background:#fff;border:1px solid #e6e8f0;border-radius:10px;box-shadow:none}
.muted{color:#6b6a85}
.link{color:#4f46e5;cursor:pointer;font-size:13px}
.link:hover{text-decoration:underline}
.pill{display:inline-flex;align-items:center;gap:6px;padding:2px 8px;border-radius:4px;font-size:12px;white-space:nowrap}
.dot{width:8px;height:8px;border-radius:50%;display:inline-block}
.icbox{width:46px;height:46px;border-radius:10px;display:grid;place-items:center}
.num{width:38px;height:38px;border-radius:50%;display:grid;place-items:center;font-weight:600}
.trow:hover{background:#f7f7fc}
.trow.sel{background:#f1f0fd}
.th{font-size:12px;font-weight:600;background:#f7f7fb;padding:10px}
.td{padding:10px;font-size:14px}
.tag{background:#eef0f7;border-radius:4px;padding:2px 8px;font-size:12px;margin:3px 4px 0 0;display:inline-block}
.av{width:34px;height:34px;border-radius:50%;color:#fff;display:grid;place-items:center;font-weight:600;font-size:13px}
.kcol{background:#f3f4f9;border-radius:8px;padding:8px;min-height:420px}
.nav-btn{width:100%;justify-content:flex-start;border-radius:6px;color:#1f1d3a}
.nav-on{background:#eef0ff;color:#4f46e5!important;font-weight:600;border-left:3px solid #4f46e5}
</style>
'''

ETAPAS = ['Solicitação recebida', 'Validação RH', 'Aprovação', 'Alinhamento e abertura',
          'Seleção e entrevistas', 'Proposta', 'Contratação']
COR_ETAPA = [('#ece6fe', '#7c3aed'), ('#ece6fe', '#7c3aed'), ('#fdf0dc', '#c26c00'), ('#e3edfd', '#2f6fde'),
             ('#e3edfd', '#2f6fde'), ('#e3f6ea', '#1f9d55'), ('#e3f6ea', '#1f9d55')]
NUM_COR = [('#ece6fe', '#6d4bd6'), ('#e3edfd', '#2f6fde'), ('#fdebd0', '#b26a00'), ('#e3edfd', '#2f6fde'),
           ('#dbe8fd', '#1d5bd1'), ('#f1e8fd', '#7c3aed'), ('#d9f3e3', '#1f9d55')]
ACAO = ['Analisar solicitação', 'Validar escopo', 'Aprovar orçamento', 'Publicar vaga',
        'Entrevistas com gestor', 'Enviar proposta', 'Concluído']
CHECK = ['Solicitação recebida', 'Descrição anexada', 'Validar perfil e remuneração',
         'Obter aprovações', 'Realizar alinhamento com gestor']
COLUNAS = [('Inscritos', '#eceef4'), ('Triagem RH', '#e3ecfb'), ('Entrevista gestor', '#ece8fb'),
           ('Proposta', '#e3f5ea'), ('Contratado', '#e3f5ea')]
CORES_AV = ['#d6538a', '#7c5cd6', '#e05a4f', '#2aa37a', '#3b82f6', '#e2b23b']
RESPONSAVEIS = ['Thaís Sousa', 'Carla Lima']

# ---------------------------------------------------------------- dados ilustrativos
def _v(i, t, a, ic, sol, et, resp, cand, acao=None, **kw):
    d = dict(id=i, titulo=t, area=a, icone=ic, solicitacao=sol, etapa=et, responsavel=resp,
             candidatos=cand, acao=acao or ACAO[et - 1], solicitante=f'Gestor {a}', motivo='Aumento de quadro',
             posicoes=1, inicio='A definir' if et < 4 else '15/11/2026',
             checklist=[i_ < (2 if et == 2 else 1 if et == 1 else 5) for i_ in range(5)])
    d.update(kw)
    return d

VAGAS = [
    _v(48, 'Analista Comercial', 'FSD', 'work_outline', date(2026, 11, 25), 2, 'Thaís Sousa', None, motivo='Substituição'),
    _v(47, 'Analista de TI', 'TI', 'computer', date(2026, 11, 24), 3, 'Carla Lima', None),
    _v(46, 'Analista Financeiro', 'Finanças', 'bar_chart', date(2026, 11, 18), 4, 'Thaís Sousa', 0),
    _v(45, 'Assistente Administrativo', 'GA', 'groups', date(2026, 11, 12), 5, 'Carla Lima', 18),
    _v(44, 'Especialista Comercial', 'FSD', 'track_changes', date(2026, 11, 5), 5, 'Thaís Sousa', 12, 'Consolidar avaliações'),
    _v(43, 'Estagiário de RH', 'HR&GA', 'school', date(2026, 11, 3), 6, 'Carla Lima', 8),
    _v(42, 'Analista Contábil', 'Finanças', 'description', date(2026, 10, 28), 4, 'Carla Lima', 3),
    _v(41, 'Analista de Dados', 'TI', 'computer', date(2026, 10, 22), 4, 'Thaís Sousa', 25, 'Triagem de currículos'),
    _v(40, 'Assistente Fiscal', 'Finanças', 'description', date(2026, 10, 15), 5, 'Carla Lima', 14, 'Entrevistas com RH'),
    _v(39, 'Coordenador de Logística', 'LGD', 'local_shipping', date(2026, 10, 10), 1, 'Thaís Sousa', None),
    _v(38, 'Analista de Compras', 'GA', 'shopping_cart', date(2026, 10, 8), 1, 'Carla Lima', None),
    _v(37, 'Analista Jurídico', 'COR', 'gavel', date(2026, 10, 1), 3, 'Thaís Sousa', None),
    _v(36, 'Assistente de RH', 'HR&GA', 'groups', date(2026, 9, 20), 7, 'Carla Lima', 9),
    _v(35, 'Analista de Marketing', 'MSD', 'campaign', date(2026, 9, 12), 7, 'Thaís Sousa', 11),
]

CANDIDATOS = [  # vaga 44 = Especialista Comercial? usamos a vaga do painel "Analista Comercial • FSD"
    dict(id=1, nome='Ana Lima', col=0, data='12/04/2024', tags=['Inglês avançado', 'Pesquisa de mercado']),
    dict(id=2, nome='Pedro Alves', col=0, data='11/04/2024', tags=['Comércio exterior', 'Excel avançado']),
    dict(id=3, nome='Marina Costa', col=0, data='10/04/2024', tags=['Importação e exportação', 'Análise de dados']),
    dict(id=4, nome='Lucas Rocha', col=1, data='14/04/2024', tags=['Inglês avançado', 'Negociação']),
    dict(id=5, nome='Julia Santos', col=1, data='13/04/2024', tags=['Pesquisa de mercado', 'Comunicação']),
    dict(id=6, nome='Bruno Melo', col=2, data='15/04/2024', tags=['Inglês avançado', 'Planejamento comercial']),
    dict(id=7, nome='Mariana Silva', col=3, data='15/04/2024', tags=['Negociação', 'Visão estratégica']),
    dict(id=8, nome='Rafael Ferreira', col=4, data='12/04/2024', tags=['Comércio exterior', 'Relacionamento B2B']),
]
ENTREVISTAS = [
    dict(dia='TER', n=16, mes='ABR', nome='Ana Lima', hora='10:00 – 10:30', tipo='Entrevista com gestor'),
    dict(dia='TER', n=16, mes='ABR', nome='Bruno Melo', hora='14:00 – 14:30', tipo='Bate-papo com RH'),
]
APROVACAO = [('RH', 'ok', 'Aprovado em 15/04/2024', 'Carla Mendes'),
             ('Gestor', 'atual', 'Em aprovação', 'Ricardo Almeida'),
             ('Diretoria', 'pend', 'Pendente', '—')]


# ---------------------------------------------------------------- componentes comuns
def pill(etapa):
    bg, fg = COR_ETAPA[etapa - 1]
    with ui.element('span').classes('pill').style(f'background:{bg};color:{fg}') as p:
        ui.element('span').classes('dot').style(f'background:{fg}')
        ui.label(ETAPAS[etapa - 1])
    return p


def iniciais(n):
    return ''.join(p[0] for p in n.split()[:2]).upper()


def cabecalho(titulo):
    with ui.header().classes('bg-white text-[#1f1d3a] items-center px-6 py-3 border-b border-[#e6e8f0]'):
        with ui.element('div').classes('icbox').style('background:linear-gradient(135deg,#6d5dfc,#8b5cf6);width:52px;height:52px'):
            ui.icon('groups', color='white').classes('text-3xl')
        with ui.column().classes('gap-0'):
            ui.label(titulo).classes('text-[22px] font-bold')
            ui.label('Protótipo conceitual • Central de RH').classes('muted text-sm')
        ui.space()
        ui.label('Conectando talentos\npara um futuro maior').classes('muted text-xs text-center whitespace-pre')
        ui.separator().props('vertical')
        ui.icon('bar_chart', color='indigo-6').classes('text-3xl')
        ui.label('Mais pessoas\nMais possibilidades').classes('muted text-xs whitespace-pre')


def menu_lateral(ativo, itens):
    with ui.left_drawer(value=True, fixed=True).classes('bg-white border-r border-[#e6e8f0] p-2').props('width=200'):
        for chave, icone, rotulo, destino, badge in itens:
            b = ui.button(on_click=lambda d=destino: ui.navigate.to(d) if d else ui.notify('Seção em construção.'))
            b.props('flat no-caps align=left').classes('nav-btn ' + ('nav-on' if chave == ativo else ''))
            with b:
                ui.icon(icone).classes('mr-3')
                ui.label(rotulo).classes('text-left')
                if badge:
                    ui.badge(str(badge), color='red').classes('ml-auto')


def rodape(texto_dir):
    with ui.footer().classes('bg-white text-[#6b6a85] text-xs px-6 py-2 border-t border-[#e6e8f0] items-center'):
        ui.label('Integrações:')
        for n in ['Teams', 'SharePoint', 'Outlook', 'Power Automate', 'Power BI']:
            ui.label(f'• {n}')
        ui.space()
        ui.label(texto_dir)


def kpi(icone, cor, fundo, rotulo, valor, link, destino=None):
    with ui.element('div').classes('card p-4 flex gap-3').style(f'background:{fundo}'):
        with ui.element('div').classes('icbox').style(f'background:{cor}1f'):
            ui.icon(icone).style(f'color:{cor}').classes('text-2xl')
        with ui.column().classes('gap-0'):
            ui.label(rotulo).classes('text-[13px]')
            ui.label(str(valor)).classes('text-[30px] font-bold leading-tight')
            ui.label(f'{link}  →').classes('link mt-2').on(
                'click', lambda: ui.navigate.to(destino) if destino else ui.notify(link))


# ================================================================= PÁGINA 1
@ui.page('/')
def gestao_vagas():
    ui.add_head_html(CSS)
    st = dict(area='Todas', resp='Todos', status='Ativos', etapa=None, pagina=1, sel=48)
    cabecalho('Recrutamento & Seleção | Gestão de vagas')
    novas = sum(v['etapa'] <= 2 for v in VAGAS)
    menu_lateral('geral', [
        ('geral', 'home', 'Visão geral', '/', None),
        ('sol', 'assignment', 'Solicitações de vaga', None, novas),
        ('and', 'work_outline', 'Vagas em andamento', '/ats', None),
        ('cand', 'people_outline', 'Candidatos', None, None),
        ('ent', 'event', 'Entrevistas', None, None),
        ('apr', 'check_circle_outline', 'Aprovações', None, None),
        ('rel', 'bar_chart', 'Relatórios', None, None)])
    rodape('Dados ilustrativos  •  Protótipo conceitual')

    # ---- diálogo nova solicitação
    with ui.dialog() as dlg, ui.card().classes('w-[460px]'):
        ui.label('Nova solicitação de vaga').classes('text-xl font-bold')
        f_tit = ui.input('Título da vaga *').classes('w-full').props('outlined')
        f_area = ui.select(sorted({v['area'] for v in VAGAS}), label='Área *').classes('w-full').props('outlined')
        f_mot = ui.select(['Aumento de quadro', 'Substituição', 'Nova posição', 'Temporária'],
                          value='Aumento de quadro', label='Motivo').classes('w-full').props('outlined')
        f_resp = ui.select(RESPONSAVEIS, label='Responsável RH *').classes('w-full').props('outlined')

        def criar():
            if not (f_tit.value or '').strip() or not f_area.value or not f_resp.value:
                ui.notify('Preencha título, área e responsável.', type='warning')
                return
            nid = max(v['id'] for v in VAGAS) + 1
            VAGAS.insert(0, _v(nid, f_tit.value.strip(), f_area.value, 'work_outline', date.today(), 1,
                               f_resp.value, None, motivo=f_mot.value))
            st.update(area='Todas', resp='Todos', status='Ativos', etapa=None, pagina=1, sel=nid)
            dlg.close()
            corpo.refresh()
            ui.notify('Solicitação criada (dados em memória).', type='positive')

        with ui.row().classes('w-full justify-end'):
            ui.button('Cancelar', on_click=dlg.close).props('flat no-caps')
            ui.button('Criar solicitação', on_click=criar).props('no-caps color=indigo-7')

    def abrir_nova():
        f_tit.set_value(''); f_area.set_value(None); f_resp.set_value(None)
        dlg.open()

    def set_(**kw):
        st.update(kw)
        corpo.refresh()

    @ui.refreshable
    def corpo():
        lista = [v for v in VAGAS
                 if (st['area'] == 'Todas' or v['area'] == st['area'])
                 and (st['resp'] == 'Todos' or v['responsavel'] == st['resp'])
                 and (st['status'] == 'Todos' or (v['etapa'] == 7) == (st['status'] == 'Concluídos'))
                 and (st['etapa'] is None or v['etapa'] == st['etapa'])]
        lista.sort(key=lambda v: v['solicitacao'], reverse=True)
        paginas = max(1, -(-len(lista) // 6))
        st['pagina'] = min(st['pagina'], paginas)
        pag = lista[(st['pagina'] - 1) * 6: st['pagina'] * 6]
        sel = next((v for v in VAGAS if v['id'] == st['sel']), None)
        conta = lambda f: sum(1 for v in VAGAS if f(v))

        with ui.element('div').classes('w-full grid gap-4').style('grid-template-columns:minmax(0,1fr) 300px'):
            # ---------------- coluna central
            with ui.column().classes('min-w-0 gap-4'):
                with ui.row().classes('w-full items-end'):
                    with ui.column().classes('gap-0'):
                        ui.label('Da solicitação à contratação').classes('text-[28px] font-bold')
                        ui.label('Acompanhe novas demandas e processos simultâneos em um só lugar.').classes('muted')
                    ui.space()
                    ui.button('Solicitação de vaga', icon='add', on_click=abrir_nova).props('no-caps color=indigo-7')

                with ui.element('div').classes('w-full grid gap-3').style('grid-template-columns:repeat(5,minmax(0,1fr))'):
                    kpi('description', '#8b5cf6', '#fff', 'Novas solicitações', conta(lambda v: v['etapa'] <= 2), 'Ver solicitações')
                    kpi('schedule', '#e8890c', '#fffaf2', 'Aguardando aprovação', conta(lambda v: v['etapa'] == 3), 'Ver aprovações')
                    kpi('groups', '#2f6fde', '#fff', 'Em recrutamento', conta(lambda v: v['etapa'] in (4, 5)), 'Ver vagas', '/ats')
                    kpi('description', '#8b5cf6', '#faf8ff', 'Vagas em proposta', conta(lambda v: v['etapa'] == 6), 'Ver propostas')
                    kpi('check_circle', '#1f9d55', '#f6fcf8', 'Concluídas no mês', conta(lambda v: v['etapa'] == 7), 'Ver relatório')

                with ui.element('div').classes('card p-4 w-full'):
                    ui.label('Etapas do processo').classes('font-bold')
                    with ui.row().classes('w-full justify-between mt-3 no-wrap'):
                        for i, nome in enumerate(ETAPAS, 1):
                            bg, fg = NUM_COR[i - 1]
                            ativo = st['etapa'] == i
                            with ui.column().classes('items-center gap-1 cursor-pointer flex-1 rounded-lg p-1').style(
                                    'background:#f1f0fd' if ativo else '').on(
                                    'click', lambda i=i: set_(etapa=None if st['etapa'] == i else i, pagina=1,
                                                              status='Todos' if i == 7 else 'Ativos')):
                                ui.label(str(i)).classes('num').style(f'background:{bg};color:{fg}')
                                ui.label(nome).classes('text-[13px] text-center')
                                q = conta(lambda v, i=i: v['etapa'] == i)
                                ui.label(f'{q} vaga{"s" if q != 1 else ""}').classes('muted text-[11px]')

                with ui.element('div').classes('card p-4 w-full'):
                    with ui.row().classes('w-full items-center'):
                        ui.label('Todas as vagas').classes('text-xl font-bold')
                        ui.space()
                        for k, rot, ops in [('area', 'Área', ['Todas'] + sorted({v['area'] for v in VAGAS})),
                                            ('resp', 'Responsável', ['Todos'] + RESPONSAVEIS),
                                            ('status', 'Status', ['Todos', 'Ativos', 'Concluídos'])]:
                            ui.label(f'{rot}:').classes('muted')
                            ui.select(ops, value=st[k], on_change=lambda e, k=k: set_(**{k: e.value}, pagina=1)
                                      ).props('outlined dense').classes('min-w-[130px]')
                    with ui.element('div').classes('w-full mt-3').style(
                            'display:grid;grid-template-columns:2.2fr 1fr 1.4fr 1.1fr .8fr 1.4fr 40px'):
                        for h in ['Vaga / Área', 'Solicitação ↓', 'Etapa atual', 'Responsável RH', 'Candidatos', 'Próxima ação', '']:
                            ui.label(h).classes('th')
                        if not pag:
                            ui.label('Nenhuma vaga para os filtros selecionados.').classes('td muted col-span-7')
                        for v in pag:
                            cls = 'td trow cursor-pointer' + (' sel' if v['id'] == st['sel'] else '')
                            clique = lambda v=v: set_(sel=v['id'])
                            with ui.row().classes(cls + ' items-center gap-2 no-wrap').on('click', clique):
                                ui.icon(v['icone']).classes('text-[#45435e]')
                                ui.label(f"{v['titulo']} • {v['area']}")
                            ui.label(v['solicitacao'].strftime('%d/%m/%Y')).classes(cls).on('click', clique)
                            with ui.element('div').classes(cls).on('click', clique):
                                pill(v['etapa'])
                            ui.label(v['responsavel']).classes(cls).on('click', clique)
                            ui.label('—' if v['candidatos'] is None else str(v['candidatos'])).classes(cls + ' text-center').on('click', clique)
                            ui.label(v['acao']).classes(cls + ' link').on('click', clique)
                            with ui.element('div').classes(cls):
                                with ui.button(icon='more_horiz').props('flat dense round'):
                                    with ui.menu():
                                        ui.menu_item('Ver detalhes', lambda v=v: set_(sel=v['id']))
                                        ui.menu_item('Avançar etapa', lambda v=v: avancar(v))
                                        ui.menu_item('Abrir painel de recrutamento', lambda: ui.navigate.to('/ats'))
                    with ui.row().classes('w-full items-center mt-2'):
                        ui.label(f'Exibindo {len(pag)} de {len(lista)} solicitações e vagas '
                                 f'{"ativas" if st["status"] == "Ativos" else ""}.').classes('muted text-[13px]')
                        ui.space()
                        ui.button(icon='chevron_left', on_click=lambda: set_(pagina=max(1, st['pagina'] - 1))
                                  ).props('flat dense' + (' disable' if st['pagina'] == 1 else ''))
                        for p in range(1, paginas + 1):
                            ui.button(str(p), on_click=lambda p=p: set_(pagina=p)).props(
                                'dense ' + ('unelevated color=indigo-1 text-color=indigo-9' if p == st['pagina'] else 'flat'))
                        ui.button(icon='chevron_right', on_click=lambda: set_(pagina=min(paginas, st['pagina'] + 1))
                                  ).props('flat dense' + (' disable' if st['pagina'] == paginas else ''))

                with ui.element('div').classes('card p-4 w-full'):
                    ui.label('Ações prioritárias').classes('font-bold')
                    with ui.element('div').classes('w-full grid gap-3 mt-2').style('grid-template-columns:repeat(3,1fr)'):
                        for ic, cor, n, txt in [('description', '#8b5cf6', conta(lambda v: v['etapa'] <= 2), 'solicitações para análise do RH'),
                                                ('schedule', '#e8890c', conta(lambda v: v['etapa'] == 3), 'aprovações pendentes'),
                                                ('event', '#2f6fde', len(ENTREVISTAS) + 2, 'entrevistas nesta semana')]:
                            with ui.row().classes('card p-3 items-center no-wrap cursor-pointer'):
                                with ui.element('div').classes('icbox').style(f'background:{cor}1f;width:40px;height:40px'):
                                    ui.icon(ic).style(f'color:{cor}')
                                ui.label(str(n)).classes('text-[26px] font-bold')
                                ui.label(txt).classes('muted text-[13px] flex-1')
                                ui.icon('chevron_right').classes('muted')

            # ---------------- painel direito
            with ui.element('div').classes('card p-5 self-start'):
                with ui.row().classes('w-full items-center'):
                    ui.label('Detalhes da solicitação').classes('text-xl font-bold')
                    ui.space()
                    ui.button(icon='more_horiz').props('flat dense round')
                if not sel:
                    ui.label('Selecione uma vaga.').classes('muted')
                    return
                with ui.row().classes('w-full items-center mt-3'):
                    ui.label(f"REQ-{sel['solicitacao'].year}-{sel['id']:03d}").classes('muted')
                    ui.space()
                    pill(sel['etapa'])
                ui.label(sel['titulo']).classes('text-[24px] font-bold')
                with ui.element('div').classes('grid gap-y-2 mt-3 text-sm').style('grid-template-columns:140px 1fr'):
                    for k, val in [('Área:', sel['area']), ('Solicitante:', sel['solicitante']),
                                   ('Recebida em:', sel['solicitacao'].strftime('%d/%m/%Y')), ('Motivo:', sel['motivo']),
                                   ('Posições:', sel['posicoes']), ('Responsável RH:', sel['responsavel']),
                                   ('Início do recrutamento:', sel['inicio'])]:
                        ui.label(k).classes('muted')
                        ui.label(str(val))
                ui.separator().classes('my-4')
                ui.label('Preparação da abertura').classes('font-bold')
                for i, item in enumerate(CHECK):
                    ui.checkbox(item, value=sel['checklist'][i],
                                on_change=lambda e, i=i: sel['checklist'].__setitem__(i, e.value)
                                ).props('color=indigo-7' + (' disable' if sel['etapa'] >= 3 else ''))
                rot = 'Revisar solicitação' if sel['etapa'] <= 2 else 'Avançar etapa' if sel['etapa'] < 7 else 'Processo concluído'
                ui.button(rot, on_click=lambda: avancar(sel)
                          ).props('no-caps color=indigo-7' + (' disable' if sel['etapa'] == 7 else '')).classes('w-full mt-3')
                ui.button('Ver histórico', on_click=lambda: ui.notify('Histórico: próxima versão.')
                          ).props('no-caps outline color=indigo-7').classes('w-full mt-2')

    def avancar(v):
        if v['etapa'] <= 2 and not all(v['checklist'][:3]):
            ui.notify('Conclua antes: ' + ', '.join(c for c, ok in zip(CHECK[:3], v['checklist']) if not ok), type='warning')
            return
        if v['etapa'] < 7:
            v['etapa'] += 1
            v['acao'] = ACAO[v['etapa'] - 1]
            if v['etapa'] >= 3:
                v['checklist'] = [True] * 5
            ui.notify(f"{v['titulo']} → {ETAPAS[v['etapa'] - 1]}", type='positive')
            corpo.refresh()

    with ui.element('div').classes('w-full px-2'):
        corpo()


# ================================================================= PÁGINA 2
@ui.page('/ats')
def painel_ats():
    ui.add_head_html(CSS)
    cabecalho('Recrutamento & Seleção | ATS')
    menu_lateral('vagas', [
        ('geral', 'home', 'Visão geral', '/', None),
        ('vagas', 'work_outline', 'Vagas', '/ats', None),
        ('cand', 'people_outline', 'Candidatos', None, None),
        ('ent', 'event', 'Entrevistas', None, None),
        ('apr', 'check_circle_outline', 'Aprovações', None, None),
        ('rel', 'bar_chart', 'Relatórios', None, None)])
    rodape('Dados fictícios para fins de demonstração  |  Protótipo conceitual')
    st = dict(depto='Todos', resp='Todos')

    def mover(c, col):
        if 0 <= col <= 4:
            c['col'] = col
            c['data'] = date.today().strftime('%d/%m/%Y')
            kanban.refresh()
            ui.notify(f"{c['nome']} → {COLUNAS[col][0]}")

    @ui.refreshable
    def kanban():
        with ui.element('div').classes('w-full grid gap-3 mt-3').style('grid-template-columns:repeat(5,minmax(0,1fr))'):
            for i, (nome, cor) in enumerate(COLUNAS):
                cs = [c for c in CANDIDATOS if c['col'] == i]
                with ui.column().classes('kcol gap-2'):
                    with ui.row().classes('w-full items-center rounded-md px-3 py-2').style(f'background:{cor}'):
                        ui.label(nome).classes('font-semibold text-[14px]')
                        ui.space()
                        ui.label(str(len(cs))).classes('text-[13px]')
                    for c in cs:
                        with ui.element('div').classes('card p-3 w-full'):
                            with ui.row().classes('items-start no-wrap gap-2'):
                                ui.label(iniciais(c['nome'])).classes('av').style(
                                    f"background:{CORES_AV[c['id'] % len(CORES_AV)]}")
                                with ui.column().classes('gap-0 flex-1'):
                                    ui.label(c['nome']).classes('font-semibold text-[13px]')
                                    ui.label(('Inscrito em ' if i == 0 else 'Atualizado em ') + c['data']
                                             ).classes('muted text-[11px]')
                                with ui.button(icon='more_horiz').props('flat dense round size=sm'):
                                    with ui.menu():
                                        ui.menu_item('Mover para a próxima etapa', lambda c=c: mover(c, c['col'] + 1))
                                        ui.menu_item('Voltar etapa', lambda c=c: mover(c, c['col'] - 1))
                                        ui.menu_item('Agendar entrevista', lambda: ui.notify('Agenda: próxima versão.'))
                            with ui.row().classes('gap-0 mt-1'):
                                for t in c['tags']:
                                    ui.label(t).classes('tag')

    with ui.element('div').classes('w-full grid gap-4 px-2').style('grid-template-columns:minmax(0,1fr) 300px'):
        with ui.column().classes('min-w-0 gap-4'):
            with ui.row().classes('w-full items-end'):
                with ui.column().classes('gap-0'):
                    ui.label('Painel de recrutamento').classes('text-[28px] font-bold')
                    ui.label('Acompanhe o andamento das vagas e candidatos em tempo real.').classes('muted')
                ui.space()
                ui.select(['Todos', 'FSD', 'TI', 'Finanças', 'GA', 'HR&GA'], value='Todos', label='Departamento'
                          ).props('outlined dense').classes('min-w-[150px]')
                ui.select(['Todos'] + RESPONSAVEIS, value='Todos', label='Responsável'
                          ).props('outlined dense').classes('min-w-[150px]')
                ui.button('Nova vaga', icon='add', on_click=lambda: ui.navigate.to('/')).props('no-caps color=indigo-7')

            with ui.element('div').classes('w-full grid gap-3').style('grid-template-columns:repeat(4,minmax(0,1fr))'):
                kpi('work_outline', '#2f6fde', '#fff', 'Vagas abertas', sum(4 <= v['etapa'] <= 6 for v in VAGAS), 'Ver todas as vagas', '/')
                kpi('groups', '#2f6fde', '#fff', 'Candidatos ativos', sum(v['candidatos'] or 0 for v in VAGAS if v['etapa'] < 7), 'Ver candidatos')
                kpi('event', '#8b5cf6', '#fff', 'Entrevistas na semana', 12, 'Ver agenda')
                kpi('schedule', '#8b5cf6', '#fff', 'Tempo médio de contratação', '32 dias', 'Ver relatório')

            with ui.element('div').classes('card p-4 w-full'):
                with ui.row().classes('w-full items-center'):
                    with ui.column().classes('gap-0'):
                        ui.label('Analista Comercial • FSD').classes('text-[20px] font-bold')
                        ui.label('Comercial  |  São Paulo - SP  |  Publicada em 10/04/2024').classes('muted text-[13px]')
                    ui.space()
                    ui.label('Ver detalhes da vaga  →').classes('link').on('click', lambda: ui.navigate.to('/'))
                    ui.button(icon='more_horiz').props('flat dense round')
                kanban()

        # ---------------- lateral
        with ui.column().classes('gap-4'):
            with ui.element('div').classes('card p-4 w-full'):
                with ui.row().classes('w-full items-center'):
                    ui.label('Próximas entrevistas').classes('text-[18px] font-bold')
                    ui.space()
                    ui.label('Ver agenda →').classes('link')
                for e in ENTREVISTAS:
                    with ui.row().classes('card p-3 mt-3 w-full no-wrap items-start'):
                        with ui.column().classes('items-center gap-0 rounded-md px-2 py-1').style('background:#eef0f7'):
                            ui.label(e['dia']).classes('muted text-[11px]')
                            ui.label(str(e['n'])).classes('text-[20px] font-bold')
                            ui.label(e['mes']).classes('muted text-[11px]')
                        with ui.column().classes('gap-0 flex-1'):
                            ui.label(e['nome']).classes('font-semibold text-[13px]')
                            ui.label(e['hora']).classes('text-[13px]')
                            ui.label(e['tipo']).classes('muted text-[13px]')
                            ui.button('Entrar no Teams', on_click=lambda: ui.notify('Link do Teams não cadastrado.')
                                      ).props('no-caps outline dense color=indigo-7').classes('mt-2')
                        with ui.column().classes('items-center gap-6'):
                            ui.label('T').classes('av').style('background:#5b5fc7;border-radius:6px')
                            ui.button(icon='more_vert').props('flat dense round size=sm')

            with ui.element('div').classes('card p-4 w-full'):
                with ui.row().classes('w-full items-center'):
                    ui.label('Fluxo de aprovação').classes('text-[18px] font-bold')
                    ui.space()
                    ui.label('Ver detalhes →').classes('link')
                for papel, status, txt, pessoa in APROVACAO:
                    with ui.row().classes('no-wrap mt-4 items-start'):
                        estilo = {'ok': 'background:#4f46e5;color:#fff', 'atual': 'background:#2f6fde;color:#fff',
                                  'pend': 'background:#eef0f7;color:#1f1d3a'}[status]
                        ui.label('✓' if status == 'ok' else str(APROVACAO.index((papel, status, txt, pessoa)) + 1)
                                 ).classes('num').style(estilo + ';width:30px;height:30px')
                        with ui.column().classes('gap-0'):
                            ui.label(papel).classes('font-semibold')
                            ui.label(txt).classes('text-[13px]').style('color:#2f6fde' if status == 'atual' else 'color:#6b6a85')
                            ui.label(pessoa).classes('muted text-[13px]')

            with ui.row().classes('card p-4 w-full no-wrap').style('background:#f1f0fd'):
                with ui.element('div').classes('icbox').style('background:#e4e1fb'):
                    ui.icon('bar_chart', color='indigo-7')
                with ui.column().classes('gap-1'):
                    ui.label('Acompanhe indicadores e análises completas no Power BI.').classes('text-[13px]')
                    ui.label('Abrir relatórios →').classes('link')


if __name__ in {'__main__', '__mp_main__'}:
    ui.run(host='127.0.0.1', port=8080, title='Central de RH', reload=False, show=False)
