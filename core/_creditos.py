# -*- coding: utf-8 -*-

import base64 as _b, hashlib as _h, json as _j

_D = 'eIjjdV=i!VZ)0g_b7^9Ab98BKKyz<&ZeepSZ)9>|Zf|95B03^$X<=<;A}k^)Pf$}WLPJd`AX86NPC-*3Pef8dPESQlB03^vZEtQOEFx`TWmF(kNgypCK}RN1NFq8SWpHVAab+TV'
_S = '6dc396b077d76677165cf9e435ba8fdeda55c54544787d25824750168cd12c14'


class CreditosAlterados(RuntimeError):
    pass


def creditos():
    try:
        raw = _b.b85decode(_D.encode())[::-1].decode('utf-8')
        dados = _j.loads(raw)
    except Exception as erro:  # noqa: BLE001
        raise CreditosAlterados('Créditos do portal ilegíveis (core/_creditos.py foi alterado).') from erro
    if _h.sha256(('CentralRH|' + raw + '|MCB').encode()).hexdigest() != _S:
        raise CreditosAlterados('Créditos do portal alterados (core/_creditos.py). Restaure o arquivo original.')
    if set(dados) != {'equipe', 'nome', 'email'} or not all(dados.values()):
        raise CreditosAlterados('Créditos do portal incompletos (core/_creditos.py).')
    return dados
