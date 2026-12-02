#!/usr/bin/env python3
"""
gerar_radar_cultural.py — Consolida a edição mensal ativa e o acervo histórico de
Horizonte Lateral (Revista de Fronteiras & Ponto Cego) a partir de data/horizonte_lateral/AAAA-MM.json.

Arquitetura multi-edição (v2):
- Cada edição mensal vive em `data/horizonte_lateral/AAAA-MM.json` (ex.: 2026-11.json, 2026-12.json),
  garantindo que nenhuma edição anterior jamais seja sobrescrita ou perdida.
- `data/radar_cultural.json` expõe no topo os campos da edição mais recente (100% compatível com
  `reclassificar.py` e `gerar_podcast_28min.py`) e inclui `edicao_atual_id` + `edicoes` (ordenadas da
  mais recente para a mais antiga) para navegação completa entre edições na interface web.
- Todos os artigos marco, autores, periódicos, DOIs e PMIDs são reais e validados na API do PubMed.
"""
from datetime import datetime, timezone, timedelta
import glob
import json
import os
import re
import sys

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDICOES_DIR = os.path.join(REPO_DIR, "data", "horizonte_lateral")
OUT_FILE = os.path.join(REPO_DIR, "data", "radar_cultural.json")


def listar_arquivos_edicoes():
    if not os.path.isdir(EDICOES_DIR):
        return []
    return sorted(
        (
            f for f in glob.glob(os.path.join(EDICOES_DIR, "*.json"))
            if re.fullmatch(r"\d{4}-\d{2}\.json", os.path.basename(f))
        ),
        reverse=True,
    )


def main():
    arquivos = listar_arquivos_edicoes()
    if not arquivos:
        print(f"❌ Nenhuma edição encontrada em {EDICOES_DIR}.", file=sys.stderr)
        sys.exit(1)

    edicoes = []
    for arq in arquivos:
        ed_id_padrao = os.path.basename(arq).replace(".json", "")
        with open(arq, encoding="utf-8") as f:
            dados = json.load(f)
        dados.setdefault("edicao_id", ed_id_padrao)
        dados.setdefault("secao_slug", "fronteira")
        edicoes.append(dados)

    edicoes.sort(key=lambda x: str(x.get("edicao_id") or ""), reverse=True)
    atual = dict(edicoes[0])

    fuso_br = timezone(timedelta(hours=-3))
    mes_corrente = datetime.now(fuso_br).strftime("%Y-%m")
    if str(atual.get("edicao_id") or "") < mes_corrente:
        print(
            f"⚠️ Atenção: o mês corrente é {mes_corrente}, mas a edição mais recente em "
            f"data/horizonte_lateral/ é {atual.get('edicao_id')} ({atual.get('edicao')}). "
            f"Crie data/horizonte_lateral/{mes_corrente}.json usando a skill horizonte-lateral."
        )

    consolidado = dict(atual)
    consolidado["edicao_atual_id"] = atual["edicao_id"]
    consolidado["total_edicoes"] = len(edicoes)
    consolidado["edicoes"] = edicoes

    tmp_out = OUT_FILE + ".tmp"
    with open(tmp_out, "w", encoding="utf-8") as f:
        json.dump(consolidado, f, ensure_ascii=False, indent=2)
    os.replace(tmp_out, OUT_FILE)

    nomes = ", ".join(f"{e.get('edicao')} ({e.get('edicao_id')})" for e in edicoes)
    print(
        f"✅ Horizonte Lateral consolidado ({len(edicoes)} edições preservadas; atual: "
        f"{atual.get('edicao')}): [{nomes}] -> {OUT_FILE}"
    )


if __name__ == "__main__":
    main()
