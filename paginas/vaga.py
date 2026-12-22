"""Página própria da vaga (v0.25): /vaga/{id}, com link direto.

Parte da Central de RH (v0.25 modular). Os nomes dos outros módulos (funções, constantes, dados em
memória) são compartilhados pelo carregador do main.py — por isso aparecem aqui sem import.
Reúne dados, checklist, candidaturas, entrevistas, aprovações, observações e histórico da vaga.
As ações usam os mesmos diálogos e regras das outras telas (nada de regra nova aqui).
"""
# flake8: noqa: F821
from nicegui import ui


def _mini(icone, cor, rotulo, valor, alerta=False):
    with ui.element('div').classes('card p-3 flex items-center gap-3').style('border-color:#fca5a5' if alerta else ''):
        with ui.element('div').classes('icbox').style(f'background:{cor}1f;width:40px;height:40px'):
            ui.icon(icone).style(f'color:{cor}')
        with ui.column().classes('gap-0 min-w-0'):
            ui.label(rotulo).classes('muted text-[11px]')
            ui.label(str(valor)).classes('text-[20px] font-bold leading-tight')


def _faixa_alerta(texto, bg='#fde8e8', fg='#b42318', icone='warning'):
    with ui.row().classes('w-full items-center no-wrap gap-2 p-2 rounded').style(f'background:{bg};color:{fg}'):
        ui.icon(icone)
        ui.label(texto).classes('text-[13px] flex-1')


@ui.page('/vaga/{vid}')
def pg_vaga(vid: int):
    if (r := guarda(None)) is not None:
        return r
    holder = layout('geral', 'Recrutamento & Seleção | Página da vaga')
    v0 = vaga_visivel(vid)
    if v0 and cands_da_vaga(vid):
        registrar_acesso('consulta', f'Página da vaga {codigo(v0)}')  # só o código da vaga, sem dados do candidato

    def atualizar(_=None):
        corpo.refresh()

    @ui.refreshable
    def corpo():
        v = vaga_visivel(vid)
        ui.label(t('← Voltar para a Visão geral')).classes('link').on('click', lambda: ui.navigate.to('/'))
        if not v:
            with ui.element('div').classes('card w-full'):
                vazio(t('Vaga não encontrada ou fora do seu acesso.'))
            return
        todas = cands_da_vaga(v['id'])
        ativos = ativos_da_vaga(v['id'])
        ids_c = {c['id'] for c in todas}
        ents = sorted((e for e in ES() if e['cand_id'] in ids_c), key=lambda e: (e['data'], hhmm(e['inicio'])))
        parada = concluida(v) or not ativa(v)
        h = hoje()

        # ---------------------------------------------------------- cabeçalho
        with ui.element('div').classes('card p-5 w-full'):
            with ui.row().classes('w-full items-start no-wrap gap-4'):
                with ui.element('div').classes('icbox').style('background:#eef0ff;width:56px;height:56px'):
                    ui.icon(ICONES.get(v['area'], 'work_outline'), color='indigo-6').classes('text-3xl')
                with ui.column().classes('gap-1 flex-1 min-w-0'):
                    with ui.row().classes('items-center gap-2'):
                        ui.label(codigo(v)).classes('muted')
                        pill(v['etapa'])
                        sit_pill(v)
                    ui.label(v['titulo']).classes('text-[26px] font-bold leading-tight' + (' line-through muted' if cancelada(v) else ''))
                    ui.label(t('{area} • Solicitante: {solicitante} • Responsável RH: {v}', area=v['area'], solicitante=v['solicitante'], v=(v['responsavel'] or t('A definir')))
                             ).classes('muted text-[13px]')
                with ui.row().classes('items-center gap-2 no-wrap'):
                    def acao_principal():
                        ok, motivo, _destino = pode_avancar(v)
                        if v['etapa'] <= E_VALIDACAO and ativa(v) and not ok:
                            ui.notify(motivo, type='warning')  # o checklist está logo abaixo, nesta página
                            return
                        executar_acao(holder, v, atualizar, atualizar)
                    ui.button(t(rotulo_botao(v)), icon='arrow_forward', on_click=acao_principal).props(
                        'no-caps unelevated color=indigo-7' + (' disable' if parada else ''))
                    if pode('vaga.editar', v):
                        ui.button(t('Editar'), icon='edit', on_click=lambda: dlg_vaga(holder, atualizar, v)).props('no-caps outline color=indigo-7')
                    with ui.button(icon='more_horiz').props('flat dense round'):
                        with ui.menu():
                            if v['etapa'] in RECRUTAMENTO and not cancelada(v):
                                ui.menu_item(t('Abrir painel de recrutamento'), lambda: ui.navigate.to(f"/ats?vaga_id={v['id']}"))
                            if v['etapa'] == E_PROPOSTA and ativa(v):
                                ui.menu_item(t('Aprovações da contratação'), lambda: ui.navigate.to('/aprovacoes'))
                            if ativa(v) and not concluida(v):
                                ui.menu_item(t('Avançar etapa'), lambda: tentar_avancar(holder, v, atualizar))
                            if v['etapa'] > E_RECEBIDA and not cancelada(v):
                                ui.menu_item(t('Voltar etapa'), lambda: voltar_etapa(holder, v, atualizar))
                            ui.separator()
                            itens_situacao(holder, v, atualizar)
                            ui.menu_item(t('Ver histórico completo'), lambda: ui.navigate.to(f"/historico?vaga_id={v['id']}"))
            # linha do tempo das etapas
            with ui.element('div').classes('w-full mt-4 grid gap-1').style(f'grid-template-columns:repeat({N_ETAPAS},minmax(60px,1fr))'):
                for i, nome in enumerate(ETAPAS, 1):
                    bg, fg = NUM_COR[i - 1]
                    atual = i == v['etapa']
                    with ui.column().classes('items-center gap-1').style('opacity:1' if i <= v['etapa'] else 'opacity:.4'):
                        ui.label('✓' if i < v['etapa'] else str(i)).classes('num').style(
                            f'background:{bg};color:{fg};width:30px;height:30px;font-size:13px' + (';outline:2px solid ' + fg if atual else ''))
                        ui.label(nome).classes('text-[11px] text-center leading-tight' + (' font-bold' if atual else ''))

        # ---------------------------------------------------------- alertas
        if not ativa(v) and not concluida(v):
            bg, fg, ic = COR_SIT[sit(v)]
            with ui.row().classes('w-full items-center no-wrap gap-2 p-2 rounded').style(f'background:{bg};color:{fg}'):
                ui.icon(ic)
                ui.label(t(SITUACOES[sit(v)]) + (f": {v['motivo_situacao']}" if v.get('motivo_situacao') else '')).classes('text-[13px] flex-1')
                if pode('vaga.etapa', v):
                    ui.button(t('Reativar'), on_click=lambda: dlg_situacao(holder, v, SIT_ATIVA, atualizar)).props('flat dense no-caps').style(f'color:{fg}')
        if vaga_parada(v):
            _faixa_alerta(t('Vaga parada há {dias_na_etapa} dias em “{v}” (limite de alerta: {limite} dias).', dias_na_etapa=dias_na_etapa(v), v=t(ETAPAS[v['etapa'] - 1]), limite=limite('alerta_dias_vaga', 10)), icone='hourglass_bottom')
        if v.get('prazo') and em_andamento(v) and v['prazo'] < h:
            _faixa_alerta(t('Prazo desejado vencido em {fmt} ({days} dia(s) de atraso).', fmt=fmt(v['prazo']), days=(h - v['prazo']).days), '#fff4d6', '#9a6700', 'event_busy')

        # ---------------------------------------------------------- indicadores
        proximas = [e for e in ents if not ja_ocorreu(e)]
        with grade(None, 170):
            _mini('schedule', COR_RECR, t('Dias na etapa atual'), dias_na_etapa(v), alerta=vaga_parada(v))
            _mini('groups', COR_RECR, t('Candidatos ativos'), len(ativos))
            _mini('assignment_ind', COR_CONC, t('Posições preenchidas'), f"{preenchidas(v)} de {v['posicoes']}")
            _mini('event', COR_RECR, t('Próximas entrevistas'), len(proximas))
            if v['aprovacoes']:
                _mini('fact_check', COR_APROV, t('Aprovações registradas'), f"{sum(a['ok'] for a in v['aprovacoes'])}/{len(v['aprovacoes'])}")

        with ui.element('div').classes('w-full grid gap-4 grid-cols-1 xl:grid-cols-[minmax(0,1fr)_380px]'):
            # ====================================================== coluna principal
            with ui.column().classes('min-w-0 gap-4'):
                # ---- candidaturas
                with ui.element('div').classes('card p-4 w-full'):
                    with ui.row().classes('w-full items-center gap-2'):
                        ui.label(t('Candidaturas ({n_todas})', n_todas=len(todas))).classes('font-bold')
                        ui.space()
                        if pode('cand.gerenciar', v) and v['etapa'] in RECRUTAMENTO and ativa(v):
                            ui.button(t('Selecionar candidatos'), icon='person_search',
                                      on_click=lambda: dlg_selecionar_cand(holder, atualizar, v['id'])).props('no-caps outline dense color=indigo-7')
                            ui.button(t('Novo candidato'), icon='person_add',
                                      on_click=lambda: dlg_candidato(holder, atualizar, v['id'])).props('no-caps outline dense color=indigo-7')
                    if todas:
                        with ui.row().classes('gap-2 mt-1'):
                            for i, (nome, cor) in enumerate(COLUNAS):
                                n = sum(1 for c in ativos if c['col'] == i)
                                ui.label(f'{nome}: {n}').classes('pill').style(f'background:{cor};color:#1f1d3a')
                    if not todas:
                        ui.label(t('Nenhum candidato nesta vaga ainda.')).classes('muted text-[13px] mt-2')
                    else:
                        g = tabela([t('Candidato'), t('Coluna / status'), t('Proposta'), t('Atualizado em'), ''], '1.8fr 1.5fr 1.2fr 1fr 44px')
                        with g:
                            for c in sorted(todas, key=lambda c: (not cand_ativo(c), -c['col'], c['nome'].lower())):
                                p = proposta(c)
                                with ui.element('div').classes('contents row-hover'):
                                    with ui.element('div').classes('td gap-2'):
                                        avatar(c['nome'])
                                        with ui.column().classes('gap-0 min-w-0'):
                                            ui.label(c['nome']).classes('link text-[14px]').on('click', lambda c=c: abrir_ficha(c))
                                            if c['tags']:
                                                ui.label(', '.join(c['tags'][:3])).classes('muted text-[11px]')
                                    with ui.element('div').classes('td gap-1 flex-wrap'):
                                        ui.label(t(COLUNAS[c['col']][0])).classes('pill').style(f"background:{COLUNAS[c['col']][1]};color:#1f1d3a")
                                        status_pill_cand(c)
                                    with ui.element('div').classes('td'):
                                        if p:
                                            txt = t(STATUS_PROP.get(p['status'], p['status']))
                                            if p.get('salario') is not None and pode('cand.dados', v):
                                                txt += f" • {moeda(p['salario'])}"
                                            ui.label(txt).classes('text-[12px]')
                                        else:
                                            ui.label('—').classes('muted')
                                    ui.label(fmt(c['data'])).classes('td')
                                    with ui.element('div').classes('td'):
                                        with ui.button(icon='more_horiz').props('flat dense round'):
                                            menu_candidato(holder, c, atualizar)

                # ---- entrevistas
                with ui.element('div').classes('card p-4 w-full'):
                    ui.label(t('Entrevistas ({n_ents})', n_ents=len(ents))).classes('font-bold')
                    if not ents:
                        ui.label(t('Nenhuma entrevista registrada para esta vaga.')).classes('muted text-[13px] mt-1')
                    for e in ents:
                        c = cand(e['cand_id'])
                        passou = ja_ocorreu(e)
                        with ui.row().classes('w-full items-center no-wrap gap-3 py-2' + (' opacity-60' if passou else '')).style(
                                'border-bottom:1px solid #f0f1f6'):
                            with ui.column().classes('items-center gap-0 rounded-md px-2 py-1').style('background:#eef0f7'):
                                ui.label(t(DIAS[e['data'].weekday()])).classes('muted text-[11px]')
                                ui.label(str(e['data'].day)).classes('text-[18px] font-bold leading-tight')
                                ui.label(t(MESES[e['data'].month - 1])).classes('muted text-[11px]')
                            with ui.column().classes('gap-0 flex-1 min-w-0'):
                                ui.label(f"{c['nome'] if c else '—'} • {t(e['tipo'])}").classes('font-semibold text-[13px]')
                                ui.label(f"{hhmm(e['inicio'])}–{hhmm(e['fim'])} • {t(MODALIDADES.get(e.get('modalidade') or 'teams', ''))}"
                                         + (f": {e['local']}" if e.get('local') else '')).classes('muted text-[11px]')
                                ui.label(t('Entrevistadores: ') + (', '.join(nomes_entrevistadores(e)) or t('a definir'))).classes('muted text-[11px]')
                                if passou:
                                    ui.label((t('{n_pareceres_de} parecer(es)', n_pareceres_de=len(pareceres_de(e))) if pareceres_de(e) else t('Parecer pendente'))).classes('text-[11px]').style(
                                        'color:#6b6a85' if pareceres_de(e) else 'color:#c26c00')
                            if not passou and (e.get('modalidade') or 'teams') == 'teams':
                                ui.button(t('Entrar no Teams'), on_click=lambda e=e: entrar_teams(e)).props('no-caps outline dense color=indigo-7')
                            elif passou and pode_parecer(e):
                                ui.button(t('Parecer'), icon='rate_review', on_click=lambda e=e: dlg_parecer(holder, e, atualizar)).props(
                                    'no-caps outline dense color=indigo-7')

                # ---- aprovações da contratação
                if v['aprovacoes']:
                    with ui.element('div').classes('card p-4 w-full'):
                        with ui.row().classes('w-full items-center'):
                            ui.label(t('Aprovações da contratação')).classes('font-bold')
                            ui.space()
                            ui.label(t('Abrir controle →')).classes('link').on('click', lambda: ui.navigate.to('/aprovacoes'))
                        ui.label(t('Controle interno do RH: a aprovação oficial acontece no Approvals.')).classes('muted text-xs')
                        fluxo(v)

                # ---- histórico recente
                hist = [x for x in HISTORICO if x.get('vaga_id') == v['id']][:15]
                with ui.element('div').classes('card p-4 w-full'):
                    with ui.row().classes('w-full items-center'):
                        ui.label(t('Histórico recente')).classes('font-bold')
                        ui.space()
                        if pode('historico', v):
                            ui.label(t('Ver completo →')).classes('link').on('click', lambda: ui.navigate.to(f"/historico?vaga_id={v['id']}"))
                    if not hist:
                        ui.label(t('Nenhuma alteração registrada.')).classes('muted text-[13px] mt-1')
                    for x in hist:
                        ui.label(f"{x['quando'].strftime('%d/%m/%Y %H:%M')} — {x['txt']}").classes('text-[13px] mt-1')

            # ====================================================== coluna lateral
            with ui.column().classes('gap-4 w-full'):
                # ---- dados da vaga
                with ui.element('div').classes('card p-4 w-full'):
                    ui.label(t('Dados da vaga')).classes('font-bold')
                    with ui.element('div').classes('grid gap-y-2 gap-x-2 mt-2 text-sm').style('grid-template-columns:140px 1fr'):
                        for k, val in [('Departamento:', v['area']), ('Solicitante:', v['solicitante']),
                                       ('Responsável RH:', v['responsavel'] or t('A definir')), ('Registrada em:', fmt(v['solicitacao'])),
                                       ('Na etapa desde:', fmt(v.get('data_etapa'))), ('Motivo:', t(v['motivo'] or '')),
                                       ('Posições:', t('{n} de {total} preenchida(s)', n=preenchidas(v), total=v['posicoes'])), ('Local:', v['local']),
                                       ('Início do recrutamento:', fmt(v['inicio'])),
                                       ('Contrato:', t(TIPOS_CONTRATO.get(v.get('tipo_contrato'), 'A definir'))),
                                       ('Prioridade:', t(PRIORIDADES.get(v.get('prioridade') or 'normal', 'Normal'))),
                                       ('Prazo desejado:', fmt(v.get('prazo'))), ('Faixa salarial:', faixa(v)),
                                       ('Concluída em:', fmt(v['conclusao']) if v.get('conclusao') else '—')]:
                            ui.label(t(k)).classes('muted')
                            ui.label(str(val))
                    if v['descricao']:
                        ui.label(v['descricao']).classes('text-[13px] mt-3 p-2 rounded whitespace-pre-line').style('background:#f7f7fb')

                # ---- checklist
                with ui.element('div').classes('card p-4 w-full'):
                    ui.label(t('Preparação da abertura')).classes('font-bold')

                    def marcar(i, valor):
                        if negar('vaga.checklist', v):
                            atualizar()
                            return
                        if v['etapa'] >= E_SELECAO or v['checklist'][i] == valor or cancelada(v):
                            atualizar()  # tela desatualizada: outra pessoa já mudou a vaga
                            return
                        v['checklist'][i] = valor
                        if gravar('vaga', v):
                            log(f"{v['titulo']}: “{CHECK[i]}” {'concluído' if valor else 'reaberto'}", v['id'])
                        else:
                            atualizar()
                    for i, item in enumerate(CHECK):
                        ui.checkbox(t(item), value=v['checklist'][i], on_change=lambda e, i=i: marcar(i, e.value)).props(
                            'color=indigo-7' + (' disable' if v['etapa'] >= E_SELECAO or cancelada(v) or not pode('vaga.checklist', v) else ''))
                    if v['etapa'] <= E_VALIDACAO:
                        ui.label(t('Os 3 primeiros itens são obrigatórios para iniciar o alinhamento e a abertura.')).classes('muted text-xs')

                # ---- observações da equipe
                obs = obs_da_vaga(v)
                with ui.element('div').classes('card p-4 w-full'):
                    with ui.row().classes('w-full items-center'):
                        ui.label(t('Observações da equipe ({n_obs})', n_obs=len(obs))).classes('font-bold')
                        ui.space()
                        ui.button(t('Abrir'), icon='forum', on_click=lambda: dlg_obs_vaga(holder, v, atualizar)).props('flat dense no-caps color=indigo-7')
                    if not obs:
                        ui.label(t('Nenhuma observação.')).classes('muted text-[13px] mt-1')
                    for o in obs[:4]:
                        with ui.column().classes('w-full gap-0 p-2 rounded mt-2').style('background:#f7f7fb'):
                            ui.label(f"{o['autor'] or '—'} • {o['quando'].strftime('%d/%m/%Y %H:%M')}").classes('muted text-[11px]')
                            ui.label(o['texto'][:240] + ('…' if len(o['texto']) > 240 else '')).classes('text-[13px] whitespace-pre-line')
                    if len(obs) > 4:
                        ui.label(t('+ {v} observação(ões) anteriores', v=len(obs) - 4)).classes('muted text-xs mt-1')

    with ui.column().classes('w-full gap-4'):
        corpo()
 