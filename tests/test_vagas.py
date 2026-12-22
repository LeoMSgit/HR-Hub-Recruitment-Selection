import unittest
from app.vagas import VagasDemo

class VagasTest(unittest.TestCase):
    def setUp(self):
        self.demo = VagasDemo()

    def test_filtros(self):
        self.assertEqual(len(self.demo.listar()), 6)
        self.assertEqual(len(self.demo.listar(status='Concluídos', etapa=7)), 1)
        self.assertEqual([v.etapa for v in self.demo.listar(area='TI', etapa=2)], [2])

    def test_criacao(self):
        vaga = self.demo.criar('  Vaga de teste  ', 'TI', 'RH Demo A')
        self.assertEqual((vaga.titulo, vaga.etapa), ('Vaga de teste', 1))
        self.assertEqual(self.demo.listar()[0], vaga)

    def test_validacao(self):
        for dados in [(' ', 'TI', 'RH Demo A'), ('Vaga válida', 'Inexistente', 'RH Demo A')]:
            with self.assertRaises(ValueError):
                self.demo.criar(*dados)
        self.assertEqual(len(self.demo.listar(status='Todos')), 7)
