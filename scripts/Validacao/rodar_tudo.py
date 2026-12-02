#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
rodar_tudo.py
==============

Roda, em sequência, todas as métricas e todos os gráficos dos corpora. A raiz do repositório é descoberta
pela localização deste arquivo, então funciona de qualquer pasta (sempre no repositório onde ele está).

Etapas, para cada corpus:
  0. verificar_respostas      confere duplicadas/faltando (só relatório, não interrompe)
  1. resultados               métricas lexical e exata (gera os CSVs que os gráficos usam)
  2. resultados_por_campo
  3. comparação_batches
  4. contagem_triplas
  5. graficos_resumo
  6. checagem_consenso
  7. gerar_graficos           um gráfico por CSV resultados_Respostas_*.csv existente
  8. bootstrap_ic             IC 95% e diferenças pareadas
  9. grafico_prompts_ic       barras com IC e efeito contra SemRegras
Opcional (--carb): rodar_carb e bootstrap_carb para cada tarefa (lento).

Uma etapa que falha não interrompe as outras; no fim há um resumo com o que falhou.

USO
    python scripts/Validacao/rodar_tudo.py                          # bia e oiec_pt, 10 lotes
    python scripts/Validacao/rodar_tudo.py --corpus bia
    python scripts/Validacao/rodar_tudo.py --corpus oiec_pt oiec_pt_abs --B 10000
    python scripts/Validacao/rodar_tudo.py --carb
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
VAL = RAIZ / "scripts" / "Validacao"
TAREFAS_CARB = ["abstractive", "dpto", "oiec", "ptoiedp", "semregras", "regrasbia", "regrasbiacompleto", "oiecsimples"]

falhas: list[str] = []
falhas_obrigatorias: list[str] = []
# Etapas só de gráfico ou diagnóstico não impedem a exportação. Todas as outras são obrigatórias.
NAO_OBRIGATORIAS = ("grafico", "gerar_graficos", "graficos_resumo", "comparação_batches")


def rodar(rotulo: str, args: list[str]) -> bool:
    print(f"\n>>> {rotulo}", flush=True)
    t0 = time.time()
    r = subprocess.run([sys.executable, "-X", "utf8", *args], cwd=RAIZ)
    ok = r.returncode == 0
    print(f"<<< {'ok' if ok else 'FALHOU (código ' + str(r.returncode) + ')'} em {time.time() - t0:.0f}s", flush=True)
    if not ok:
        falhas.append(rotulo)
        if not any(k in rotulo for k in NAO_OBRIGATORIAS):
            falhas_obrigatorias.append(rotulo)
    return ok


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", nargs="*", default=["bia", "oiec_pt"])
    ap.add_argument("--lotes", type=int, default=10)
    ap.add_argument("--B", type=int, default=5000, help="reamostragens do bootstrap_ic")
    ap.add_argument("--carb", action="store_true", help="inclui rodar_carb e bootstrap_carb (lento)")
    ap.add_argument("--exportar-parcial", action="store_true",
                    help="exporta mesmo se etapas obrigatórias falharem, gravando os arquivos com sufixo _PARCIAL e um aviso no LEIA-ME")
    a = ap.parse_args()
    inicio = time.time()

    print(f"raiz: {RAIZ}\npython: {sys.executable}")
    if not (RAIZ / "Respostas").is_dir():
        sys.exit(f"ERRO: {RAIZ / 'Respostas'} não existe; este não parece o repositório oficial.")

    for c in a.corpus:
        print(f"\n{'#' * 20} CORPUS: {c} {'#' * 20}")
        L = str(a.lotes)
        rodar(f"{c}: verificar_respostas", [str(VAL / "verificar_respostas.py"), "--corpus", c, "--lotes", L])
        rodar(f"{c}: resultados", [str(VAL / "resultados.py"), "--corpus", c])
        rodar(f"{c}: resultados_por_campo", [str(VAL / "resultados_por_campo.py"), "--corpus", c, "--lotes", L])
        rodar(f"{c}: comparação_batches", [str(VAL / "comparação_batches.py"), "--corpus", c, "--lotes", L])
        rodar(f"{c}: contagem_triplas", [str(VAL / "contagem_triplas.py"), "--corpus", c, "--lotes", L])
        rodar(f"{c}: graficos_resumo", [str(VAL / "graficos_resumo.py"), "--corpus", c, "--lotes", L])
        rodar(f"{c}: checagem_consenso", [str(VAL / "checagem_consenso.py"), "--corpus", c, "--lotes", L])

        csvs = sorted((RAIZ / "Outputs" / "metricas" / c / f"{L}_batches").glob("resultados_Respostas_*.csv"))
        if csvs:
            rodar(f"{c}: gerar_graficos ({len(csvs)} CSVs)",
                  [str(VAL / "gerar_graficos.py"), *[str(p.relative_to(RAIZ)) for p in csvs]])
        else:
            print(f"[{c}] nenhum resultados_Respostas_*.csv, pulando gerar_graficos")
            falhas.append(f"{c}: gerar_graficos (sem CSVs)")

        rodar(f"{c}: bootstrap_ic", [str(VAL / "bootstrap_ic.py"), "--corpus", c, "--lotes", L, "--B", str(a.B)])
        rodar(f"{c}: grafico_prompts_ic", [str(VAL / "grafico_prompts_ic.py"), "--corpus", c])

        # análises que alimentam as abas do Excel
        rodar(f"{c}: analise_pronomes_transitividade", [str(VAL / "analise_pronomes_transitividade.py"), "--corpus", c, "--lotes", L])
        rodar(f"{c}: distribuicao_triplas_por_sentenca", [str(VAL / "distribuicao_triplas_por_sentenca.py"), "--corpus", c, "--lotes", L])
        rodar(f"{c}: contagem_variantes", [str(VAL / "contagem_variantes.py"), "--corpus", c, "--lotes", L])
        rodar(f"{c}: caracterizar_corpus", [str(VAL / "caracterizar_corpus.py"), "--corpus", c, "--lotes", L])
        if c in ("bia", "oiec_pt"):        # precisam de prompts de regras e de SemRegras, que só existem nos corpora extrativos
            rodar(f"{c}: correlacao_triplas_f1", [str(VAL / "correlacao_triplas_f1.py"), "--corpus", c, "--lotes", L])
            rodar(f"{c}: concordancia_entre_sistemas", [str(VAL / "concordancia_entre_sistemas.py"), "--corpus", c, "--lotes", L])

        if a.carb:
            for t in TAREFAS_CARB:
                rodar(f"{c}/{t}: rodar_carb", [str(VAL / "rodar_carb.py"), "--corpus", c, "--tarefa", t])
                rodar(f"{c}/{t}: bootstrap_carb", [str(VAL / "bootstrap_carb.py"), "--corpus", c, "--tarefa", t])

    # Resultados desatualizados: CSV de métricas que NÃO foi regravado nesta execução (a etapa que o gera falhou,
    # ou a pasta de respostas foi removida). Como Outputs/ não vai para o git, isso passaria despercebido.
    for c in a.corpus:
        metr = RAIZ / "Outputs" / "metricas" / c / f"{a.lotes}_batches"
        velhos = [p.name for padrao in ("resultados_Respostas_*.csv", "contagem_triplas_Respostas_*.csv")
                  for p in metr.glob(padrao) if p.stat().st_mtime < inicio - 2]
        if velhos:
            print(f"\n[{c}] CSV(s) NÃO regravados nesta execução (desatualizados): {', '.join(sorted(velhos))}")
            falhas.append(f"{c}: resultados desatualizados ({len(velhos)} CSV)")
            falhas_obrigatorias.append(f"{c}: resultados desatualizados ({len(velhos)} CSV)")

    if a.corpus:
        parcial = bool(falhas_obrigatorias)
        if parcial and not a.exportar_parcial:
            print("\nEXPORTAÇÃO CANCELADA: há etapas obrigatórias com falha ou resultados desatualizados (lista abaixo).")
            print("Corrija e rode de novo, ou use --exportar-parcial para exportar mesmo assim, marcado como PARCIAL.")
        else:
            # sem --corpus o exportar_excel usa os três corpora (bia, oiec_pt e oiec_pt_abs) com o que já estiver em Outputs/
            extra = [] if set(a.corpus) == {"bia", "oiec_pt"} else ["--corpus", *a.corpus]
            saida_num, saida_comp = [], []
            if parcial:
                aviso = "PARCIAL. Etapas com problema nesta execução: " + "; ".join(falhas_obrigatorias)
                extra += ["--aviso", aviso]
                saida_num = ["--saida", "Outputs/resultados_consolidados_PARCIAL.xlsx"]
                saida_comp = ["--saida", "Outputs/comparativo_extracoes_PARCIAL.xlsx"]
            rodar("exportar_excel (valores numéricos)", [str(VAL / "exportar_excel.py"), *extra, *saida_num, "--lotes", str(a.lotes)])
            rodar("gerar_planilha_comparativa (comparativo_extracoes)",
                  [str(RAIZ / "gerar_planilha_comparativa.py"), "--todos", "--batch", str(a.lotes), *saida_comp])

    print("\n" + "=" * 60)
    if falhas:
        print(f"{len(falhas)} etapa(s) com problema:")
        for f in falhas:
            print("  -", f)
    else:
        print("FEITO: todas as etapas terminaram sem erro.")
    if falhas_obrigatorias:
        sys.exit(1)


if __name__ == "__main__":
    main()
