# -*- coding: utf-8 -*-
"""
Testes de regressão da política de pontuação e das proteções de coleta.

Rodar (da raiz do repositório):
    python -m unittest discover -s tests -v

Política testada
  1. Sentença da predição que NÃO casa com o gold: as triplas dela são falsos positivos.
  2. Registro duplicado de uma sentença já pontuada: vale só o primeiro, e é contado em n_registros_duplicados.
  3. Sentença duplicada no gold: erro explícito.
  4. O bootstrap espelha a política do avaliador.
  5. O arquivo final de respostas não é sobrescrito se a reconstrução perderia linhas (a menos que forcar=True).
  6. dividir.py remove lotes obsoletos de uma divisão anterior.
"""
import json
import logging
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts" / "Validacao"))
sys.path.insert(0, str(RAIZ / "scripts" / "formatacao"))

logging.disable(logging.CRITICAL)

import resultados  # noqa: E402
import bootstrap_ic  # noqa: E402
import _coleta_comum  # noqa: E402
import dividir  # noqa: E402

S1 = "A prefeitura inaugurou a nova biblioteca."
S1_ALTERADA = "A prefeitura inaugurou uma biblioteca nova no centro."
T_OK = {"arg1": "A prefeitura", "rel": "inaugurou", "arg2": "a nova biblioteca"}
T_ERRADA = {"arg1": "O prefeito", "rel": "viajou", "arg2": "para Lisboa"}


def escrever_jsonl(caminho: Path, registros) -> Path:
    caminho.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in registros) + "\n", encoding="utf-8")
    return caminho


def registro(sentenca, triplas, chave="relations"):
    return {"sentence": sentenca, chave: triplas}


class PoliticaDePontuacao(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.gold = escrever_jsonl(self.dir / "gold.jsonl", [registro(S1, [T_OK], chave="gold")])

    def tearDown(self):
        self.tmp.cleanup()

    def avaliar(self, registros):
        pred = escrever_jsonl(self.dir / "pred.jsonl", registros)
        return resultados.avaliar_par(str(self.gold), str(pred))

    def test_sentenca_sem_casamento_conta_como_falso_positivo(self):
        r = self.avaliar([registro(S1, [T_OK]), registro(S1_ALTERADA, [T_OK, T_ERRADA])])
        self.assertEqual(r.n_pred_sem_match, 1)
        self.assertEqual(r.n_triplas_sem_match, 2)
        self.assertAlmostEqual(r.precisao_lexical, 1 / 3)      # 1 acerto e 2 falsos positivos
        self.assertAlmostEqual(r.recall_lexical, 1.0)

    def test_modelo_que_altera_o_texto_nao_escapa_da_precisao(self):
        # só a sentença alterada: antes, as triplas eram ignoradas e a precisão ficava 0/0 em vez de 0
        r = self.avaliar([registro(S1_ALTERADA, [T_OK, T_ERRADA])])
        self.assertEqual(r.precisao_lexical, 0.0)
        self.assertEqual(r.recall_lexical, 0.0)
        self.assertEqual(r.n_gold_sem_cobertura, 1)

    def test_registro_duplicado_vale_so_o_primeiro(self):
        r = self.avaliar([registro(S1, [T_OK]), registro(S1, [T_ERRADA])])
        self.assertEqual(r.n_registros_duplicados, 1)
        self.assertAlmostEqual(r.precisao_lexical, 1.0)         # a tripla errada do duplicado não entra
        self.assertAlmostEqual(r.recall_lexical, 1.0)

    def test_duplicata_nao_dobra_os_acertos(self):
        r = self.avaliar([registro(S1, [T_OK]), registro(S1, [T_OK])])
        self.assertEqual(r.n_registros_duplicados, 1)
        self.assertAlmostEqual(r.f1_lexical, 1.0)

    def test_gold_com_sentenca_duplicada_e_erro(self):
        gold = escrever_jsonl(self.dir / "gold_dup.jsonl", [registro(S1, [T_OK], "gold"), registro(S1, [T_OK], "gold")])
        pred = escrever_jsonl(self.dir / "pred.jsonl", [registro(S1, [T_OK])])
        with self.assertRaises(ValueError):
            resultados.avaliar_par(str(gold), str(pred))

    def test_bootstrap_espelha_a_politica(self):
        chaves = [resultados._normalizar_sentenca(S1)]
        gold = {chaves[0]: resultados.extrair_triplas(registro(S1, [T_OK], "gold"))}
        pred = escrever_jsonl(self.dir / "pred.jsonl", [registro(S1, [T_OK]), registro(S1, [T_ERRADA]), registro(S1_ALTERADA, [T_OK, T_ERRADA])])
        m, extra = bootstrap_ic.contadores_por_sentenca(chaves, gold, pred, resultados.LexicalMatcher(0.5), com_extra=True)
        self.assertEqual(m.tolist(), [[1, 0, 0]])               # duplicata ignorada
        self.assertEqual(extra, 2)                              # triplas da sentença sem casamento


class ProtecaoDaColeta(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.bruto = self.dir / "_bruto"
        self.bruto.mkdir()
        self.lotes = [Path("sentencas_parte_1.jsonl"), Path("sentencas_parte_2.jsonl")]
        self.final = self.dir / "modelo.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def test_acrescentar_lote_novo_e_permitido(self):
        (self.bruto / "parte_1.txt").write_text('{"sentence":"a","relations":[]}', encoding="utf-8")
        _coleta_comum.reconstruir_arquivo_final(self.bruto, self.lotes, self.final)
        (self.bruto / "parte_2.txt").write_text('{"sentence":"b","relations":[]}', encoding="utf-8")
        _coleta_comum.reconstruir_arquivo_final(self.bruto, self.lotes, self.final)
        self.assertIn('"b"', self.final.read_text(encoding="utf-8"))

    def test_correcao_manual_nao_e_sobrescrita_sem_forcar(self):
        (self.bruto / "parte_1.txt").write_text('{"sentence":"a","relations":[]}', encoding="utf-8")
        _coleta_comum.reconstruir_arquivo_final(self.bruto, self.lotes, self.final)
        self.final.write_text('{"sentence":"a","relations":[{"arg1":"x","rel":"y","arg2":"z"}]}', encoding="utf-8")   # correção manual
        (self.bruto / "parte_2.txt").write_text('{"sentence":"b","relations":[]}', encoding="utf-8")
        with self.assertRaises(FileExistsError):
            _coleta_comum.reconstruir_arquivo_final(self.bruto, self.lotes, self.final)
        self.assertIn('"arg1":"x"', self.final.read_text(encoding="utf-8"))                     # arquivo intacto
        _coleta_comum.reconstruir_arquivo_final(self.bruto, self.lotes, self.final, forcar=True)
        self.assertNotIn('"arg1":"x"', self.final.read_text(encoding="utf-8"))


class DividirLotes(unittest.TestCase):
    def test_remove_lotes_obsoletos(self):
        with tempfile.TemporaryDirectory() as t:
            base = Path(t)
            entrada10 = base / "e10.jsonl"
            entrada10.write_text("".join(json.dumps({"sentence": f"s{i}"}) + "\n" for i in range(10)), encoding="utf-8")
            dividir.dividir_jsonl(str(entrada10), 5, str(base / "saida"))
            pasta = base / "saida" / "5_sentencas"
            self.assertEqual(len(list(pasta.glob("sentencas_parte_*.jsonl"))), 5)
            entrada6 = base / "e6.jsonl"
            entrada6.write_text("".join(json.dumps({"sentence": f"s{i}"}) + "\n" for i in range(6)), encoding="utf-8")
            dividir.dividir_jsonl(str(entrada6), 5, str(base / "saida"))
            restantes = sorted(p.name for p in pasta.glob("sentencas_parte_*.jsonl"))
            self.assertEqual(restantes, ["sentencas_parte_1.jsonl", "sentencas_parte_2.jsonl", "sentencas_parte_3.jsonl"])


if __name__ == "__main__":
    unittest.main()
