"""Tela "Listas configuráveis" (v0.27) — só para quem administra cadastros.

Parte da Central de RH (modular). Os nomes dos outros módulos (funções, constantes, dados em memória)
são compartilhados pelo carregador do main.py — por isso aparecem aqui sem import.
Cada ação grava no MySQL antes de mudar a memória; as mudanças valem na hora, para todos os usuários.
"""
# flake8: noqa: F821
from nicegui import ui


@ui.page('/listas')
def pg_listas():
    if (r := guarda('admin.cadastros')) is not None:
        return r
    holder = layout('listas', 'Recrutamento & Seleção | Listas configuráveis')
    titulo_secao(t('Listas configuráveis'), t('Opções dos formulários. As mudanças valem na hora, para todos os usuários.'))
    with ui.row().classes('card p-3 w-full items-start no-wrap gap-2').style('background:#f7f9fc'):
        ui.icon('info', color='indigo-6')
        ui.label(t('Não são configuráveis: as etapas do processo e as colunas do quadro de candidatos. As regras do sistema '
                 '(por exemplo, “só vai para Contratado com proposta aceita”) e os relatórios dependem delas; '
                 'mudar nome ou quantidade exige alteração no código.')).classes('text-[13px]')

    def aplicar(nome, novos, texto_log, ok_msg):
        """Salva (MySQL primeiro), registra no histórico e atualiza a tela. True se deu certo."""
        if negar('admin.cadastros'):
            return False
        try:
            salvar_lista(nome, novos)
        except ValueError as erro:
            ui.notify(str(erro), type='warning')
            return False
        except Exception as erro:  # noqa: BLE001
            if 'too long' in str(erro).lower():
                _avisar(t('Não foi possível gravar: aplique a migração 0016 (alembic upgrade head) e tente de novo. Nada foi alterado.'))
            else:
                _avisar(t('Erro ao salvar no MySQL — nada foi alterado: {mensagem_erro}', mensagem_erro=db.mensagem_erro(erro)))
            return False
        log(f"Lista “{LISTAS_CFG[nome]['titulo']}”: {texto_log}")
        ui.notify(ok_msg, type='positive')
        corpo.refresh()
        return True

    def adicionar(nome, campo):
        cfg = LISTAS_CFG[nome]
        atuais = list(cfg['alvo'])
        texto = _limpar(campo.value)
        erro = erro_item(nome, texto, atuais)
        if erro:
            campo.error = erro
            return
        if len(atuais) >= cfg['maximo']:
            ui.notify(t('Esta lista aceita no máximo {maximo} itens.', maximo=cfg['maximo']), type='warning')
            return
        aplicar(nome, atuais + [texto], f'item “{texto}” adicionado', 'Item adicionado.')

    def mover(nome, i, delta):
        atuais = list(LISTAS_CFG[nome]['alvo'])
        j = i + delta
        if not 0 <= j < len(atuais):
            return
        atuais[i], atuais[j] = atuais[j], atuais[i]
        aplicar(nome, atuais, f'“{atuais[j]}” movido para a posição {j + 1}', 'Ordem atualizada.')

    def remover(nome, i):
        atuais = list(LISTAS_CFG[nome]['alvo'])
        if len(atuais) <= LISTAS_CFG[nome]['minimo']:
            ui.notify(t('A lista precisa ter ao menos um item.'), type='warning')
            return
        item = atuais[i]
        uso = uso_do_item(nome, item)
        texto = f'Remover “{item}” da lista?\n'
        texto += (f'{uso} registro(s) existente(s) usam este valor e continuam exibindo-o normalmente; '
                  'só deixa de ser opção para novos cadastros.' if uso else 'Nenhum registro existente usa este valor.')

        def go():
            atuais2 = list(LISTAS_CFG[nome]['alvo'])
            if item in atuais2:
                atuais2.remove(item)
                aplicar(nome, atuais2, f'item “{item}” removido', 'Item removido.')
        dlg_confirmar(holder, t('Remover item'), texto, t('Remover'), go)

    def renomear(nome, i):
        atuais = list(LISTAS_CFG[nome]['alvo'])
        antigo = atuais[i]
        d, card = novo_dialogo(holder, t('Renomear item do checklist'), 480)
        with card:
            campo = ui.input(t('Texto do item'), value=antigo,
                             validation=lambda x: erro_item(nome, x, list(LISTAS_CFG[nome]['alvo']), ignorar=i)).classes('w-full').props(
                'outlined maxlength=60')
            ui.label(t('Só o texto muda. Os itens já marcados continuam marcados, e os 3 primeiros seguem obrigatórios para sair de '
                     '“Validação RH” (a regra é pela posição, não pelo texto).')).classes('muted text-xs')

        def salvar():
            if not campo.validate():
                ui.notify(t('Corrija o campo destacado.'), type='warning')
                return
            novo = _limpar(campo.value)
            if novo == antigo:
                d.close()
                return
            copia = list(LISTAS_CFG[nome]['alvo'])
            copia[i] = novo
            if aplicar(nome, copia, f'“{antigo}” renomeado para “{novo}”', 'Item renomeado.'):
                d.close()
        botoes(d, card, t('Salvar'), salvar)
        d.open()

    def restaurar(nome):
        padrao = ', '.join(f'“{x}”' for x in LISTAS_PADRAO[nome])
        dlg_confirmar(holder, t('Restaurar padrão'), t('Voltar “{titulo}” para o padrão do sistema?\n{padrao}', titulo=t(LISTAS_CFG[nome]['titulo']), padrao=padrao),
                      t('Restaurar'), lambda: aplicar(nome, None, 'restaurada para o padrão', 'Lista restaurada.'))

    @ui.refreshable
    def corpo():
        for nome, cfg in LISTAS_CFG.items():
            itens = list(cfg['alvo'])
            fixo = cfg['tamanho_fixo']
            personalizada = itens != LISTAS_PADRAO[nome]
            with ui.element('div').classes('card p-4 w-full'):
                with ui.row().classes('w-full items-center gap-2'):
                    ui.label(t(cfg['titulo'])).classes('font-bold text-[16px]')
                    ui.label((t('Personalizada') if personalizada else t('Padrão'))).classes('pill').style(
                        'background:#e3edfd;color:#2f6fde' if personalizada else 'background:#eef0f7;color:#45435e')
                    ui.space()
                    if personalizada:
                        ui.button(t('Restaurar padrão'), icon='restart_alt', on_click=lambda n=nome: restaurar(n)).props(
                            'flat dense no-caps color=indigo-7')
                ui.label(t('Aparece em: ') + t(cfg['onde']) + (t(' • 5 itens fixos: só o texto pode mudar') if fixo else t(' • até {maximo} itens de {max_chars} caracteres', maximo=cfg['maximo'], max_chars=cfg['max_chars']))).classes('muted text-xs')
                for i, item in enumerate(itens):
                    with ui.row().classes('w-full items-center no-wrap gap-2 py-1').style('border-bottom:1px solid #f0f1f6'):
                        ui.label(str(i + 1)).classes('muted text-[12px] w-5')
                        ui.label(item).classes('flex-1 text-[14px]')
                        if not fixo:
                            uso = uso_do_item(nome, item)
                            ui.label((t('{uso} em uso', uso=uso) if uso else t('sem uso'))).classes('muted text-[11px]')
                        ui.button(icon='arrow_upward', on_click=lambda n=nome, i=i: mover(n, i, -1)).props(
                            'flat dense round size=sm' + (' disable' if i == 0 else '')).tooltip(t('Subir'))
                        ui.button(icon='arrow_downward', on_click=lambda n=nome, i=i: mover(n, i, 1)).props(
                            'flat dense round size=sm' + (' disable' if i == len(itens) - 1 else '')).tooltip(t('Descer'))
                        if fixo:
                            ui.button(icon='edit', on_click=lambda n=nome, i=i: renomear(n, i)).props('flat dense round size=sm').tooltip(t('Renomear'))
                        else:
                            ui.button(icon='delete_outline', on_click=lambda n=nome, i=i: remover(n, i)).props(
                                'flat dense round size=sm color=grey-8' + (' disable' if len(itens) <= cfg['minimo'] else '')).tooltip(t('Remover'))
                if not fixo:
                    with ui.row().classes('w-full items-start no-wrap gap-2 mt-2'):
                        campo = ui.input(t('Novo item'), validation=lambda x, n=nome: (
                            erro_item(n, x, list(LISTAS_CFG[n]['alvo'])) if (x or '').strip() else None)).props(
                            f"outlined dense maxlength={cfg['max_chars'] + 20}").classes('flex-1')
                        campo.on('keydown.enter', lambda n=nome, c=campo: adicionar(n, c))
                        ui.button(t('Adicionar'), icon='add', on_click=lambda n=nome, c=campo: adicionar(n, c)).props(
                            'unelevated no-caps color=indigo-9')
                if nome in ('motivos', 'tipos'):
                    ui.label(t('Para corrigir um texto: adicione o correto e remova o antigo. Registros já gravados mantêm o texto que tinham.')
                             ).classes('muted text-xs mt-1')

    with ui.column().classes('w-full gap-4'):
        corpo()
 