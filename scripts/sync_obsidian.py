#!/usr/bin/env python3
"""
sync_obsidian.py — Sincronização curada e não-destrutiva da Bancada Comentada -> Obsidian (LUCHM_Brain).

Regras editoriais:
- Envia para `02_Fontes/Papers/` APENAS artigos:
  1. Essenciais identificados pela curadoria (`importancia == "alta"`), OU
  2. Salvos via ícone de bookmark (`catalogo` em `data/interacoes.json`), OU
  3. Anotados pela equipe (`anotacoes` em `data/interacoes.json`), OU
  4. Com ficha de bancada escrita por alguém (`leitura.<uid>.fichas` em `data/interacoes.json`,
     bloco que a página passou a enviar em 14/12/2026).
- Atualiza notas existentes de forma NÃO-DESTRUTIVA: preserva `status_leitura` editado,
  tags extras e toda a seção manual a partir de `## 🔗 Conexões com o LUCHM` / `## 📝 Notas Pessoais`.
- Incorpora o enriquecimento completo em 5 blocos (`resumo_blocos`), `faisca_lateral`,
  anotações da equipe e mapeamento direto de `programa` para os 10 MOCs em `01_Atlas/`.
- Faz `git fetch origin main` (sem falhar se o repo local estiver sujo) para capturar
  bookmarks recém-salvos pelo navegador em `data/interacoes.json`.
"""

import argparse
import json
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
DEFAULT_JSON = REPO_DIR / "data" / "edicao_atual.json"
DEFAULT_INTERACOES = REPO_DIR / "data" / "interacoes.json"
DEFAULT_IMPORTADOS = REPO_DIR / "data" / "importados.json"
DEFAULT_VAULT = Path("/Users/fabiogomes/Documents/LUCHM_Brain")

AUTO_START = "<!-- BANCADA:AUTO:START -->"
AUTO_END = "<!-- BANCADA:AUTO:END -->"
MANUAL_ANCHOR = "## 🔗 Conexões com o LUCHM"

PROGRAMA_TO_MOC = {
    "Repasto Sanguíneo HFHS & Metabolismo do Vetor": ["[[MOC_02_Alimentacao_Sanguinea_Aedes]]"],
    "Imunidade de Vetores & RNAi": ["[[MOC_01_Imunidade_e_Memoria]]", "[[MOC_06_Xenovigilancia]]"],
    "Biologia Celular de Plasmodium & Bloqueio de Transmissão": ["[[MOC_04_PlasmoVet_Malaria]]"],
    "Microscopia Eletrônica de Volume & Bioimagem": ["[[MOC_05_Ultraestrutura_e_Bioimagem]]"],
    "Malária Cerebral & Neuroinflamação": ["[[MOC_04_PlasmoVet_Malaria]]", "[[MOC_01_Imunidade_e_Memoria]]"],
    "Controle de Pragas & Bioinseticidas": [
        "[[MOC_08_Pragas_Agricolas_NEM]]",
        "[[MOC_10_Hemocitos_Intestino_Anticarsia_Bt]]",
    ],
    "Polifosfato Inorgânico & Acidocalcisomas": ["[[MOC_09_PolyP_Osso_Mesenquimal]]"],
    "Neurobiologia, Neuropeptídeos & Eixo Intestino-Cérebro": ["[[MOC_07_SNC_Mosquitos]]"],
    "Imunometabolismo & Reprogramação Celular": ["[[MOC_01_Imunidade_e_Memoria]]"],
    "Vigilância Bibliográfica Geral": ["[[MOC_03_Epidemiologia_de_Precisao]]"],
}

TEMA_TO_MOC_FALLBACK = {
    "vetor": ["[[MOC_02_Alimentacao_Sanguinea_Aedes]]", "[[MOC_06_Xenovigilancia]]"],
    "cerebro": ["[[MOC_07_SNC_Mosquitos]]"],
    "hospedeiro": ["[[MOC_01_Imunidade_e_Memoria]]", "[[MOC_04_PlasmoVet_Malaria]]"],
    "ciclo": ["[[MOC_04_PlasmoVet_Malaria]]"],
    "metodos": ["[[MOC_05_Ultraestrutura_e_Bioimagem]]", "[[MOC_03_Epidemiologia_de_Precisao]]"],
}


def sanitize_filename(name: str) -> str:
    name = re.sub(r'[\\/*?:"<>|]', "", str(name or ""))
    name = re.sub(r"\s+", "_", name.strip())
    return name[:80]


def yaml_escape(val: str) -> str:
    return str(val or "").replace("\\", "\\\\").replace('"', "'").replace("\n", " ").strip()


def load_interacoes_merged(interacoes_path: Path, fetch_remote: bool = True) -> dict:
    """Carrega data/interacoes.json local e mescla com origin/main sem exigir working tree limpo."""
    local_data = {"sinais": {}, "catalogo": [], "anotacoes": [], "leitura": {}}
    if interacoes_path.exists():
        try:
            local_data = json.loads(interacoes_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    if not fetch_remote:
        return local_data

    try:
        subprocess.run(
            ["git", "fetch", "origin", "main"],
            cwd=REPO_DIR,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        res = subprocess.run(
            ["git", "show", "origin/main:data/interacoes.json"],
            cwd=REPO_DIR,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            remote_data = json.loads(res.stdout)
            # Usar o mais recente por timestamp, preservando união de usuários
            merged = {"sinais": {}, "catalogo": [], "anotacoes": [], "leitura": {}}

            cat_by_uid = {}
            for src in (local_data, remote_data):
                for entry in src.get("catalogo") or []:
                    uid = entry.get("_id") or "membro"
                    prev = cat_by_uid.get(uid)
                    if not prev or (entry.get("atualizado") or "") >= (prev.get("atualizado") or ""):
                        cat_by_uid[uid] = entry
            merged["catalogo"] = list(cat_by_uid.values())

            anot_by_uid = {}
            for src in (local_data, remote_data):
                for entry in src.get("anotacoes") or []:
                    uid = entry.get("_id") or "membro"
                    prev = anot_by_uid.get(uid)
                    if not prev or (entry.get("atualizado") or "") >= (prev.get("atualizado") or ""):
                        anot_by_uid[uid] = entry
            merged["anotacoes"] = list(anot_by_uid.values())

            merged["sinais"] = {**(local_data.get("sinais") or {}), **(remote_data.get("sinais") or {})}

            # Fichas de bancada: uma entrada por pessoa, a mais recente por carimbo de hora.
            leitura_por_uid = {}
            for src in (local_data, remote_data):
                for uid, bloco in (src.get("leitura") or {}).items():
                    prev = leitura_por_uid.get(uid)
                    if not prev or (bloco.get("atualizado") or "") >= (prev.get("atualizado") or ""):
                        leitura_por_uid[uid] = bloco
            merged["leitura"] = leitura_por_uid
            merged["atualizado_em"] = max(
                str(local_data.get("atualizado_em") or ""),
                str(remote_data.get("atualizado_em") or ""),
            )
            return merged
    except Exception as e:
        print(f"Aviso ao consultar interacoes.json remoto: {e}")

    return local_data


def load_importados_merged(importados_path: Path, fetch_remote: bool = True) -> list[dict]:
    """Carrega data/importados.json local e mescla com origin/main:data/importados.json."""
    by_id: dict[str, dict] = {}
    if importados_path.exists():
        try:
            raw = json.loads(importados_path.read_text(encoding="utf-8"))
            for a in raw.get("artigos") or []:
                aid = str(a.get("_id") or a.get("pmid") or a.get("doi") or a.get("url") or "").strip()
                if aid:
                    by_id[aid] = a
        except Exception:
            pass

    if fetch_remote:
        try:
            res = subprocess.run(
                ["git", "show", "origin/main:data/importados.json"],
                cwd=REPO_DIR,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                raw_r = json.loads(res.stdout)
                for a in raw_r.get("artigos") or []:
                    aid = str(a.get("_id") or a.get("pmid") or a.get("doi") or a.get("url") or "").strip()
                    if aid:
                        prev = by_id.get(aid)
                        if not prev or str(a.get("importado_em") or "") >= str(prev.get("importado_em") or ""):
                            by_id[aid] = a
        except Exception as e:
            print(f"Aviso ao consultar importados.json remoto: {e}")

    return list(by_id.values())


def extract_fichas_index(interacoes: dict) -> dict[str, list[dict]]:
    """Fichas de bancada por artigo: {id_do_artigo: [{autor, achado, limite, aplica, em}]}."""
    fichas: dict[str, list[dict]] = {}
    for uid, bloco in (interacoes.get("leitura") or {}).items():
        for aid, ficha in ((bloco or {}).get("fichas") or {}).items():
            if not isinstance(ficha, dict):
                continue
            if not any(str(ficha.get(c) or "").strip() for c in ("achado", "limite", "aplica")):
                continue
            fichas.setdefault(str(aid), []).append({**ficha, "autor": uid})
    return fichas


def extract_interactions_index(interacoes: dict) -> tuple[dict[str, list[str]], dict[str, list[dict]]]:
    """Retorna (bookmarks_by_id -> [uids], anotacoes_by_id -> [notes])."""
    bookmarks: dict[str, list[str]] = {}
    for entry in interacoes.get("catalogo") or []:
        uid = entry.get("_id") or "membro"
        for aid, meta in (entry.get("itens") or {}).items():
            if meta:
                bookmarks.setdefault(str(aid), []).append(uid)

    anotacoes: dict[str, list[dict]] = {}
    for entry in interacoes.get("anotacoes") or []:
        uid = entry.get("_id") or "membro"
        for aid, dados in (entry.get("porArtigo") or {}).items():
            itens = dados.get("itens") or []
            if itens:
                anotacoes.setdefault(str(aid), []).extend({**it, "autor": uid} for it in itens)

    return bookmarks, anotacoes


def clean_html_text(text: str) -> str:
    """Converte HTML simples (ex.: citation_abstract do The Lancet) para texto/Markdown limpo."""
    s = str(text or "").strip()
    if not s:
        return ""
    if "<" in s and ">" in s:
        s = re.sub(r"<h[1-6][^>]*>\s*", "\n**", s, flags=re.IGNORECASE)
        s = re.sub(r"\s*</h[1-6]>", ":** ", s, flags=re.IGNORECASE)
        s = re.sub(r"</p>\s*", "\n\n", s, flags=re.IGNORECASE)
        s = re.sub(r"<br\s*/?>", "\n", s, flags=re.IGNORECASE)
        s = re.sub(r"<[^>]+>", " ", s)
        s = re.sub(r"[ \t]+", " ", s)
        s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def resolve_mocs(art: dict) -> list[str]:
    programa = (art.get("programa") or "").strip()
    mocs = list(PROGRAMA_TO_MOC.get(programa) or [])
    if not mocs:
        tema = (art.get("tema") or "").strip().lower()
        mocs = list(TEMA_TO_MOC_FALLBACK.get(tema, ["[[MOC_01_Imunidade_e_Memoria]]"]))

    blob = " ".join([
        str(art.get("titulo") or ""),
        str(art.get("resumo") or ""),
        str(art.get("implicacao") or ""),
    ]).lower()

    extra_rules = [
        (("dengue", "arbovir", "zika", "chikungunya", "yellow fever"), ["[[MOC_03_Epidemiologia_de_Precisao]]", "[[MOC_06_Xenovigilancia]]"]),
        (("aedes", "blood meal", "repasto", "hfhs", "lipoforina"), ["[[MOC_02_Alimentacao_Sanguinea_Aedes]]"]),
        (("trained immunity", "imunidade treinada", "aag2"), ["[[MOC_01_Imunidade_e_Memoria]]"]),
        (("plasmodium", "malaria", "malária", "anopheles"), ["[[MOC_04_PlasmoVet_Malaria]]"]),
        (("polyphosphate", "polifosfato", "acidocalcisom"), ["[[MOC_09_PolyP_Osso_Mesenquimal]]"]),
        (("anticarsia", "bacillus thuringiensis"), ["[[MOC_10_Hemocitos_Intestino_Anticarsia_Bt]]"]),
    ]
    for keywords, targets in extra_rules:
        if any(k in blob for k in keywords):
            for t in targets:
                if t not in mocs:
                    mocs.append(t)
    return mocs


def resolve_cross_links(art: dict) -> tuple[list[str], list[str]]:
    """Retorna (hipoteses_ou_projetos, experimentos_ou_analises) vinculados no LUCHM_Brain."""
    blob = " ".join([
        str(art.get("titulo") or ""),
        str(art.get("resumo") or ""),
        str(art.get("programa") or ""),
        str(art.get("implicacao") or ""),
    ]).lower()

    hipoteses: list[str] = []
    experimentos: list[str] = []

    if any(k in blob for k in ("dengue", "arbovir", "zika", "chikungunya", "epidemiol", "suitability", "burden")):
        hipoteses.append("[[Plano_Cientifico_Missing_Case_Epidemiologia]]")
        experimentos.extend([
            "[[BRT_Training_Validation_Report_Epidemiologia]]",
            "[[2026-06-30_Guia_Xenovigilancia_Rio_Portos]]",
            "[[MOC_Zotero_Wolbachia_BRT]]",
        ])
    if any(k in blob for k in ("trained immunity", "imunidade treinada", "aag2")):
        hipoteses.append("[[Hipotese_Trained_Immunity_Aag2_Independente_ROS]]")
    if any(k in blob for k in ("aedes", "blood meal", "repasto", "hfhs", "triacilglicerol", "lipid")):
        experimentos.append("[[2026-07-14_PLOS_Pearl_BloodMeal_Annotated_Outline]]")
    if any(k in blob for k in ("plasmodium", "malaria", "malária", "macrofag", "macrófag")):
        hipoteses.append("[[Hipotese_Modulacao_Lipidica_e_Clearance_PlasmoVet]]")
        experimentos.append("[[EXP-2026-10-PlasmoVet-Macrofagos]]")
    if any(k in blob for k in ("polyphosphate", "polifosfato")):
        hipoteses.append("[[Hipotese_PolyP_Dicotomia_Mineralizacao_Diferenciacao]]")

    return (hipoteses or ["[[...]]"], experimentos or ["[[...]]"])


def index_existing_papers(papers_dir: Path) -> dict[str, Path]:
    """Mapeia pmid -> Path de notas existentes em 02_Fontes/Papers para evitar duplicatas."""
    by_pmid: dict[str, Path] = {}
    if not papers_dir.exists():
        return by_pmid
    for md in papers_dir.glob("*.md"):
        try:
            head = md.read_text(encoding="utf-8", errors="ignore")[:900]
            m = re.search(r'^pmid:\s*"?([^"\n]+)"?', head, re.MULTILINE)
            if m:
                by_pmid[m.group(1).strip()] = md
        except Exception:
            pass
    return by_pmid


def parse_existing_user_fields(text: str) -> tuple[str, str | None]:
    """Extrai status_leitura preservado e seção manual (se editada ou existente)."""
    status_leitura = "triado"
    m_status = re.search(r"^status_leitura:\s*([^\n]+)", text, re.MULTILINE)
    if m_status:
        val = m_status.group(1).strip().strip('"').strip("'")
        if val and val != "triado":
            status_leitura = val

    manual_section = None
    if AUTO_END in text:
        tail = text.split(AUTO_END, 1)[1]
        # Remover separadores '---' excedentes no início da seção manual
        tail = re.sub(r"^(?:\s*---\s*\n)+", "", tail).lstrip("\n")
        if tail.strip() and not _is_unmodified_manual_template(tail):
            manual_section = tail
    elif MANUAL_ANCHOR in text:
        idx = text.index(MANUAL_ANCHOR)
        tail = text[idx:].strip()
        if tail and not _is_unmodified_manual_template(tail):
            manual_section = tail + "\n"

    return status_leitura, manual_section


def _is_unmodified_manual_template(tail: str) -> bool:
    """Retorna True se a seção manual contém apenas placeholders [[...]] sem edições do usuário."""
    default_prefixes = (
        MANUAL_ANCHOR,
        "- **Programas:**",
        "- **Hipóteses em Teste:** [[...]]",
        "- **Experimentos Relacionados:** [[...]]",
        "- **Hipóteses / Projetos:** [[...]]",
        "- **Experimentos / Análises:** [[...]]",
        "## 📝 Notas Pessoais",
    )
    for line in tail.splitlines():
        s = line.strip()
        if not s:
            continue
        if not any(s.startswith(p) for p in default_prefixes):
            return False
    return True


def build_auto_body(art: dict, anotacoes: list[dict], motivos: list[str], fichas: list[dict] | None = None) -> str:
    titulo = (art.get("titulo") or "Sem Título").strip()
    autores = (art.get("autores") or "Desconhecido").strip()
    revista = (art.get("revista") or "Periódico").strip()
    ano = str(art.get("ano") or datetime.now().year)
    pmid = str(art.get("pmid") or art.get("_id") or "").strip()
    doi = (art.get("doi") or "").strip()
    score = float(art.get("score", 0) or 0)
    tema = (art.get("tema") or "").strip().lower()
    programa = (art.get("programa") or "").strip()
    estagio = (art.get("estagio") or "circulacao").strip()
    visto_em = (art.get("visto_em") or "").strip()

    blocos = art.get("resumo_blocos") or {}
    racional = clean_html_text(blocos.get("racional") or "")
    metodologia = clean_html_text(blocos.get("metodologia") or art.get("metodo") or "")
    resultados = clean_html_text(blocos.get("resultados") or art.get("resumo") or "")
    ancoragem = clean_html_text(blocos.get("ancoragem_luchm") or "")
    implicacoes = clean_html_text(blocos.get("implicacoes") or art.get("implicacao") or "")
    faisca = clean_html_text(blocos.get("faisca_lateral") or art.get("faisca_lateral") or "")

    pmid_link = f"[{pmid}](https://pubmed.ncbi.nlm.nih.gov/{pmid}/)" if pmid.isdigit() else (pmid or "—")
    doi_link = f"[{doi}](https://doi.org/{doi})" if doi else "—"
    motivo_badge = " · ".join(motivos)

    lines = [
        f"# {titulo}",
        "",
        f"> **Autores:** {autores}",
        f"> **Periódico:** *{revista}* ({ano}) | **PMID:** {pmid_link} | **DOI:** {doi_link}",
        f"> **Programa LUCHM:** {programa or '—'} | **Score:** `{score:.0f}` | **Tema:** `{tema}` | **Estágio:** `{estagio}`",
        f"> **Curadoria:** `{motivo_badge}`" + (f" | **Edição:** `{visto_em}`" if visto_em else ""),
        "",
        "---",
        "",
    ]

    if implicacoes:
        lines += ["## 💡 Achado Central & Implicações para o LUCHM", implicacoes, ""]
    if racional:
        lines += ["## 🎯 Racional & Problema", racional, ""]
    if metodologia:
        lines += ["## 🔬 Metodologia & Modelo Experimental", metodologia, ""]
    if resultados:
        lines += ["## 📊 Resultados Principais", resultados, ""]
    if ancoragem:
        lines += ["## 🧭 Ancoragem Programática", ancoragem, ""]
    if faisca:
        lines += ["## ⚡ Faísca Lateral (Próximo Experimento)", faisca, ""]

    for ficha in (fichas or []):
        autor = ficha.get("autor") or "grupo"
        data_f = str(ficha.get("em") or "")[:10]
        cabecalho = f"## 🧪 Ficha de Bancada — `[[{autor}]]`" + (f" ({data_f})" if data_f else "")
        lines += [cabecalho, ""]
        for campo, rotulo in (("achado", "Achado"), ("limite", "Limite"), ("aplica", "Onde se aplica")):
            valor = clean_html_text(str(ficha.get(campo) or "")).strip()
            if valor:
                lines.append(f"- **{rotulo}:** {valor}")
        lines.append("")

    if anotacoes:
        lines += ["## 🗒️ Anotações da Bancada", ""]
        for an in anotacoes:
            tipo = str(an.get("tipo") or "nota").upper()
            autor = an.get("autor") or "grupo"
            data_an = str(an.get("em") or "")[:10]
            trecho = (an.get("trecho") or "").strip()
            nota = (an.get("nota") or "").strip()
            lines.append(f"- **[{tipo}]** `[[{autor}]]` ({data_an}):")
            if trecho:
                lines.append(f'  > "{trecho}"')
            if nota:
                lines.append(f"  - {nota}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def render_note(
    art: dict,
    mocs: list[str],
    motivos: list[str],
    anotacoes: list[dict],
    fichas: list[dict] | None = None,
    status_leitura: str = "triado",
    manual_section: str | None = None,
) -> str:
    pmid = sanitize_filename(art.get("pmid") or art.get("_id") or "sem_id")
    ano = art.get("ano") or datetime.now().year
    autores = (art.get("autores") or "Desconhecido").strip()
    primeiro_autor = sanitize_filename(autores.split(",")[0].split(" ")[0].strip() if autores else "Autor")
    titulo = yaml_escape(art.get("titulo") or "Sem Título")
    revista = yaml_escape(art.get("revista") or "Periódico")
    doi = yaml_escape(art.get("doi") or "")
    tema = yaml_escape((art.get("tema") or "").lower())
    programa_nome = yaml_escape(art.get("programa") or "")
    score = float(art.get("score", 0) or 0)
    importancia = yaml_escape(art.get("importancia") or "media")
    estagio = yaml_escape(art.get("estagio") or "circulacao")
    visto_em = yaml_escape(art.get("visto_em") or "")
    bookmarked = "bookmark" in motivos

    tags = ["paper", "bancada"]
    if tema:
        tags.append(tema)
    if importancia == "alta":
        tags.append("essencial")
    if bookmarked:
        tags.append("bookmark")
    if "importado" in motivos:
        tags.append("importado")

    frontmatter = f"""---
tipo: paper
pmid: "{pmid}"
doi: "{doi}"
titulo: "{titulo}"
ano: {ano}
revista: "{revista}"
primeiro_autor: "{primeiro_autor}"
tema: "{tema}"
programa_luchm: "{programa_nome}"
score_relevancia: {score:.1f}
prioridade_bancada: "{importancia}"
estagio_bancada: "{estagio}"
edicao_bancada: "{visto_em}"
bookmark_bancada: {"true" if bookmarked else "false"}
motivo_obsidian: {json.dumps(motivos, ensure_ascii=False)}
programa: {json.dumps(mocs, ensure_ascii=False)}
tags: [{", ".join(tags)}]
status_leitura: {status_leitura}
---
"""

    auto_body = build_auto_body(art, anotacoes, motivos, fichas)

    if manual_section is None:
        hipoteses, experimentos = resolve_cross_links(art)
        manual_section = f"""{MANUAL_ANCHOR}
- **Programas:** {", ".join(mocs)}
- **Hipóteses / Projetos:** {", ".join(hipoteses)}
- **Experimentos / Análises:** {", ".join(experimentos)}

## 📝 Notas Pessoais
"""

    return f"{frontmatter}\n{AUTO_START}\n{auto_body}{AUTO_END}\n\n---\n\n{manual_section}"


def is_untouched_noise_note(text: str) -> tuple[bool, str]:
    """Retorna (True, prioridade) se a nota foi gerada pela Bancada como baixa/media e não foi editada pelo usuário."""
    if "bancada" not in text[:800]:
        return False, ""
    if "bookmark_bancada: true" in text[:1000]:
        return False, ""
    if re.search(r"^leitura:\s*integral", text[:2500], re.MULTILINE) or "## Por que está aqui" in text:
        return False, ""

    m_prio = re.search(r'^prioridade_bancada:\s*"?([^"\n]+)"?', text[:1000], re.MULTILINE)
    prio = (m_prio.group(1).strip().lower() if m_prio else "")
    if prio not in ("baixa", "media"):
        return False, prio

    m_status = re.search(r"^status_leitura:\s*([^\n]+)", text[:1000], re.MULTILINE)
    status = (m_status.group(1).strip().lower() if m_status else "triado")
    if status != "triado":
        return False, prio

    # Verificar se o usuário editou Hipóteses/Experimentos ou adicionou notas após Conexões
    if MANUAL_ANCHOR in text:
        tail = text.split(MANUAL_ANCHOR, 1)[1]
        # No template antigo, a seção terminava exatamente em `- **Experimentos Relacionados:** [[...]]`
        cleaned_lines = [l.strip() for l in tail.splitlines() if l.strip()]
        default_patterns = (
            "- **Programas:**",
            "- **Hipóteses em Teste:** [[...]]",
            "- **Experimentos Relacionados:** [[...]]",
            "## 📝 Notas Pessoais",
        )
        for line in cleaned_lines:
            if not any(line.startswith(p) for p in default_patterns):
                return False, prio

    return True, prio


def _frontmatter_lines(text: str) -> list[str]:
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    return m.group(1).splitlines() if m else []


def preserve_extra_frontmatter(old_content: str, new_content: str) -> str:
    """Mantém as chaves de frontmatter que este script não gera (ex.: campos do acervo de artigos:
    leitura, acesso, pdf, texto_integral, projetos, entrou_em). Sem isso, cada sync apagaria o que
    outra ferramenta ou o próprio usuário acrescentou ao frontmatter."""
    old_lines = _frontmatter_lines(old_content)
    new_lines = _frontmatter_lines(new_content)
    if not old_lines or not new_lines:
        return new_content
    new_keys = {l.split(":", 1)[0].strip() for l in new_lines if re.match(r"^[A-Za-z_]+:", l)}
    extras: list[str] = []
    keep = False
    for line in old_lines:
        if re.match(r"^[A-Za-z_]+:", line):
            keep = line.split(":", 1)[0].strip() not in new_keys
        if keep:
            extras.append(line)
    if not extras:
        return new_content
    head, rest = new_content.split("\n---\n", 1)
    return head + "\n" + "\n".join(extras) + "\n---\n" + rest


def git_auto_commit(vault_path: Path, msg: str):
    try:
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=vault_path,
            capture_output=True,
            text=True,
            check=False,
        )
        if status.stdout.strip():
            subprocess.run(["git", "add", "."], cwd=vault_path, check=False)
            subprocess.run(["git", "commit", "-m", msg], cwd=vault_path, capture_output=True, check=False)
            print(f"Git commit realizado no Vault: {msg}")
    except Exception as e:
        print(f"Aviso git commit: {e}")


def sync_obsidian(
    json_path: Path = DEFAULT_JSON,
    interacoes_path: Path = DEFAULT_INTERACOES,
    importados_path: Path = DEFAULT_IMPORTADOS,
    vault_path: Path = DEFAULT_VAULT,
    fetch_remote: bool = True,
    clean_noise: bool = False,
    dry_run: bool = False,
    auto_commit: bool = True,
):
    if not json_path.exists():
        print(f"❌ Edição não encontrada: {json_path}")
        return

    papers_dir = vault_path / "02_Fontes" / "Papers"
    papers_dir.mkdir(parents=True, exist_ok=True)

    data = json.loads(json_path.read_text(encoding="utf-8"))
    raw_arts = data.get("colecao_artigos") or {}
    articles = list(raw_arts.values()) if isinstance(raw_arts, dict) else list(raw_arts)

    interacoes = load_interacoes_merged(interacoes_path, fetch_remote=fetch_remote)
    bookmarks_idx, anotacoes_idx = extract_interactions_index(interacoes)
    fichas_idx = extract_fichas_index(interacoes)
    importados_list = load_importados_merged(importados_path, fetch_remote=fetch_remote)

    existing_by_pmid = index_existing_papers(papers_dir)

    # 1. Filtrar apenas essenciais (alta) OU bookmarked OU anotados OU importados pela extensão
    selecionados = []
    seen_keys: set[str] = set()
    for art in articles:
        keys = {str(art.get(k) or "").strip() for k in ("_id", "pmid", "doi") if art.get(k)}
        is_alta = (art.get("importancia") or "").strip().lower() == "alta"
        is_bookmarked = any(k in bookmarks_idx for k in keys)
        art_anots = []
        art_fichas = []
        for k in keys:
            art_anots.extend(anotacoes_idx.get(k, []))
            art_fichas.extend(fichas_idx.get(k, []))

        if not (is_alta or is_bookmarked or art_anots or art_fichas):
            continue

        motivos = []
        if is_alta:
            motivos.append("essencial")
        if is_bookmarked:
            motivos.append("bookmark")
        if art_anots:
            motivos.append("anotado")
        if art_fichas:
            motivos.append("ficha")

        seen_keys.update(keys)
        selecionados.append((art, motivos, art_anots, art_fichas))

    for imp in importados_list:
        keys = {str(imp.get(k) or "").strip() for k in ("_id", "pmid", "doi") if imp.get(k)}
        if keys & seen_keys:
            continue
        anots = []
        if imp.get("nota"):
            anots.append({
                "tipo": "nota",
                "autor": imp.get("importado_por") or "fabio-luchm",
                "em": imp.get("importado_em") or "",
                "nota": imp["nota"],
            })
        norm_imp = {
            "_id": imp.get("_id") or imp.get("pmid") or imp.get("doi") or sanitize_filename(imp.get("titulo") or "importado"),
            "pmid": imp.get("pmid") or "",
            "doi": imp.get("doi") or "",
            "titulo": imp.get("titulo") or "Artigo Importado",
            "autores": imp.get("autores") or "Desconhecido",
            "revista": imp.get("revista") or "Importação Direta",
            "ano": imp.get("ano") or datetime.now().year,
            "tema": imp.get("tema") or "metodos",
            "programa": imp.get("programa") or "Vigilância Bibliográfica Geral",
            "score": float(imp.get("score") or 90),
            "importancia": "alta",
            "estagio": "importado",
            "visto_em": str(imp.get("importado_em") or "")[:10],
            "resumo": imp.get("resumo") or "",
            "resumo_blocos": imp.get("resumo_blocos") or {},
        }
        seen_keys.update(keys)
        selecionados.append((norm_imp, ["importado"], anots, []))

    selecionados.sort(key=lambda pair: float(pair[0].get("score", 0) or 0), reverse=True)

    novos = 0
    atualizados = 0
    inalterados = 0
    preserved_pmids = set()

    for art, motivos, art_anots, art_fichas in selecionados:
        pmid = sanitize_filename(art.get("pmid") or art.get("_id") or "sem_id")
        preserved_pmids.add(pmid)
        ano = art.get("ano") or datetime.now().year
        autores = (art.get("autores") or "Desconhecido").strip()
        primeiro_autor = sanitize_filename(autores.split(",")[0].split(" ")[0].strip() if autores else "Autor")
        titulo = (art.get("titulo") or "Sem Título").strip()
        mocs = resolve_mocs(art)

        filepath = existing_by_pmid.get(pmid)
        if filepath is None:
            filename = f"{ano}_{primeiro_autor}_{pmid}_{sanitize_filename(titulo)[:50]}.md"
            filepath = papers_dir / filename

        status_leitura = "triado"
        manual_section = None
        old_content = None
        if filepath.exists():
            old_content = filepath.read_text(encoding="utf-8", errors="ignore")
            status_leitura, manual_section = parse_existing_user_fields(old_content)

        new_content = render_note(
            art=art,
            mocs=mocs,
            motivos=motivos,
            anotacoes=art_anots,
            fichas=art_fichas,
            status_leitura=status_leitura,
            manual_section=manual_section,
        )
        if old_content is not None:
            new_content = preserve_extra_frontmatter(old_content, new_content)

        if old_content is None:
            novos += 1
            if not dry_run:
                filepath.write_text(new_content, encoding="utf-8")
        elif old_content != new_content:
            atualizados += 1
            if not dry_run:
                filepath.write_text(new_content, encoding="utf-8")
        else:
            inalterados += 1

    # 2. Limpeza opcional de ruído (notas antigas baixa/media não editadas e sem bookmark)
    removidos = 0
    preservados_editados = 0
    if clean_noise:
        for md in list(papers_dir.glob("*.md")):
            text = md.read_text(encoding="utf-8", errors="ignore")
            m_pmid = re.search(r'^pmid:\s*"?([^"\n]+)"?', text[:900], re.MULTILINE)
            pmid_val = m_pmid.group(1).strip() if m_pmid else ""
            if pmid_val in preserved_pmids or pmid_val in bookmarks_idx or pmid_val in anotacoes_idx:
                continue
            eh_ruido, prio = is_untouched_noise_note(text)
            if eh_ruido:
                removidos += 1
                if not dry_run:
                    md.unlink()
            elif prio in ("baixa", "media"):
                preservados_editados += 1

    print(
        f"Obsidian Sync ({'DRY-RUN' if dry_run else 'OK'}): "
        f"{len(selecionados)} elegíveis (alta/bookmark/anotado/ficha) | "
        f"{novos} novos, {atualizados} atualizados, {inalterados} inalterados"
        + (f" | Limpeza: {removidos} ruídos removidos ({preservados_editados} editados preservados)" if clean_noise else "")
    )

    if auto_commit and not dry_run and (novos > 0 or atualizados > 0 or removidos > 0):
        hoje = datetime.now().strftime("%Y-%m-%d")
        partes = []
        if novos:
            partes.append(f"{novos} novos")
        if atualizados:
            partes.append(f"{atualizados} atualizados")
        if removidos:
            partes.append(f"{removidos} ruídos limpos")
        git_auto_commit(vault_path, f"chore(literature): sync bancada curada ({hoje}: {', '.join(partes)})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sync curado e não-destrutivo Bancada Comentada -> Obsidian")
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON, help="Caminho do edicao_atual.json")
    parser.add_argument("--interacoes", type=Path, default=DEFAULT_INTERACOES, help="Caminho do interacoes.json")
    parser.add_argument("--vault", type=Path, default=DEFAULT_VAULT, help="Caminho do Obsidian Vault")
    parser.add_argument("--no-fetch", action="store_true", help="Não consultar git origin/main para interacoes.json")
    parser.add_argument("--clean-noise", action="store_true", help="Remover notas antigas baixa/media não editadas")
    parser.add_argument("--dry-run", action="store_true", help="Simular sem modificar arquivos")
    parser.add_argument("--no-commit", action="store_true", help="Não fazer git commit no Vault")
    args = parser.parse_args()

    sync_obsidian(
        json_path=args.json,
        interacoes_path=args.interacoes,
        vault_path=args.vault,
        fetch_remote=not args.no_fetch,
        clean_noise=args.clean_noise,
        dry_run=args.dry_run,
        auto_commit=not args.no_commit,
    )
