from dataclasses import dataclass
from datetime import date

ETAPAS = ('Solicitação recebida', 'Validação RH', 'Aprovação', 'Alinhamento e abertura', 'Seleção e entrevistas', 'Proposta', 'Contratação')
AREAS = ('Comercial', 'TI', 'Finanças', 'Administrativo')
RESPONSAVEIS = ('RH Demo A', 'RH Demo B')

@dataclass(frozen=True)
class Vaga:
    id: int
    titulo: str
    area: str
    etapa: int
    responsavel: str
    recebida: date

class VagasDemo:
    def __init__(self):
        titulos = ('Analista Comercial', 'Analista de TI', 'Analista Financeiro', 'Assistente Administrativo', 'Especialista Comercial', 'Estágio em TI', 'Analista Contábil')
        self._vagas = [Vaga(i, titulo, AREAS[(i-1)%4], i, RESPONSAVEIS[(i-1)%2], date(2026, 11, 28-i)) for i, titulo in enumerate(titulos, 1)]

    def listar(self, area=None, responsavel=None, status='Ativos', etapa=None):
        return sorted((v for v in self._vagas if (not area or v.area == area) and (not responsavel or v.responsavel == responsavel) and (status == 'Todos' or (v.etapa == 7) == (status == 'Concluídos')) and (etapa is None or v.etapa == etapa)), key=lambda v: (v.recebida, v.id), reverse=True)

    def criar(self, titulo, area, responsavel):
        titulo = (titulo or '').strip()
        if not 3 <= len(titulo) <= 120:
            raise ValueError('Informe um título com 3 a 120 caracteres.')
        if area not in AREAS or responsavel not in RESPONSAVEIS:
            raise ValueError('Selecione uma área e um responsável válidos.')
        vaga = Vaga(max((v.id for v in self._vagas), default=0)+1, titulo, area, 1, responsavel, date.today())
        self._vagas.append(vaga)
        return vaga
