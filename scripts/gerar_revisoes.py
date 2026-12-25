#!/usr/bin/env python3
"""
gerar_revisoes.py — Funil Progressivo (Diário -> Semana -> Mês) com Conexões do Obsidian (LUCHM_Brain).

Gera:
  - data/obsidian_conexoes.json : Índice real e verificado do cofre Obsidian (versionado no Git para CI/Pages).
  - data/revisoes.json          : Revisões semanais (importantes que não deveriam ter passado) e
                                  mensais (os artigos essenciais), com contextualização/discussão
                                  progressivamente mais aprofundada e links clicáveis para o Obsidian.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import quote

REPO_DIR = Path(__file__).resolve().parent.parent
EDICAO_FILE = REPO_DIR / "data" / "edicao_atual.json"
INTERACOES_FILE = REPO_DIR / "data" / "interacoes.json"
OBSIDIAN_CACHE_FILE = REPO_DIR / "data" / "obsidian_conexoes.json"
REVISOES_FILE = REPO_DIR / "data" / "revisoes.json"
DEFAULT_VAULT = Path("/Users/fabiogomes/Documents/LUCHM_Brain")
VAULT_NAME = "LUCHM_Brain"

MESES_EXT = [
    "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
    "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
]
MESES_CURTOS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]

PROGRAMA_TO_MOC = {
    "Repasto Sanguíneo HFHS & Metabolismo do Vetor": ["MOC_02_Alimentacao_Sanguinea_Aedes"],
    "Imunidade de Vetores & RNAi": ["MOC_01_Imunidade_e_Memoria", "MOC_06_Xenovigilancia"],
    "Biologia Celular de Plasmodium & Bloqueio de Transmissão": ["MOC_04_PlasmoVet_Malaria"],
    "Microscopia Eletrônica de Volume & Bioimagem": ["MOC_05_Ultraestrutura_e_Bioimagem"],
    "Malária Cerebral & Neuroinflamação": ["MOC_04_PlasmoVet_Malaria", "MOC_01_Imunidade_e_Memoria"],
    "Controle de Pragas & Bioinseticidas": [
        "MOC_08_Pragas_Agricolas_NEM",
        "MOC_10_Hemocitos_Intestino_Anticarsia_Bt",
    ],
    "Polifosfato Inorgânico & Acidocalcisomas": [
        "MOC_09_PolyP_Osso_Mesenquimal",
        "MOC_11_PolyP_sem_VTC_Diplonemideos",
    ],
    "Neurobiologia, Neuropeptídeos & Eixo Intestino-Cérebro": ["MOC_07_SNC_Mosquitos"],
    "Imunometabolismo & Reprogramação Celular": ["MOC_01_Imunidade_e_Memoria"],
    "Vigilância Bibliográfica Geral": ["MOC_03_Epidemiologia_de_Precisao"],
}

TEMA_TO_MOC_FALLBACK = {
    "vetor": ["MOC_02_Alimentacao_Sanguinea_Aedes", "MOC_06_Xenovigilancia"],
    "cerebro": ["MOC_07_SNC_Mosquitos", "MOC_04_PlasmoVet_Malaria"],
    "hospedeiro": ["MOC_01_Imunidade_e_Memoria", "MOC_04_PlasmoVet_Malaria"],
    "ciclo": ["MOC_04_PlasmoVet_Malaria"],
    "metodos": ["MOC_05_Ultraestrutura_e_Bioimagem", "MOC_03_Epidemiologia_de_Precisao"],
}

HIGH_IMPACT_RE = re.compile(
    r"^(?:the\s+)?(?:nature|science|cell|nature medicine|nat med|nature microbiology|"
    r"nature immunology|nature communications|nat commun|science advances|sci adv|"
    r"current biology|curr biol|cell host|cell metabolism|molecular cell|mol cell|"
    r"immunity|pnas|proc natl acad sci|elife|plos biology|plos biol|plos pathogens|"
    r"plos pathog|embo|lancet)\b",
    re.IGNORECASE,
)

# Regras semânticas para conectar artigos a notas reais verificadas no LUCHM_Brain
KEYWORD_MOC_RULES = [
    (("dengue", "arbovir", "zika", "chikungunya", "yellow fever", "wolbachia"), ["MOC_03_Epidemiologia_de_Precisao", "MOC_06_Xenovigilancia"]),
    (("aedes", "blood meal", "blood-feeding", "repasto", "hfhs", "lipoforina", "heme", "hemopexin"), ["MOC_02_Alimentacao_Sanguinea_Aedes"]),
    (("trained immunity", "imunidade treinada", "aag2", "innate immune memory"), ["MOC_01_Imunidade_e_Memoria"]),
    (("plasmodium", "malaria", "malária", "anopheles", "sporozoite", "ookinete"), ["MOC_04_PlasmoVet_Malaria"]),
    (("fib-sem", "sbf-sem", "volume em", "volume electron", "cryo-et", "ultraestructur", "ultrastructur", "mitochondri"), ["MOC_05_Ultraestrutura_e_Bioimagem"]),
    (("neuropeptid", "olfact", "sensill", "sleep", "gut-brain", "kinin", "trpa1", "mosquito brain"), ["MOC_07_SNC_Mosquitos"]),
    (("polyphosphate", "polifosfato", "acidocalcisom", "vtc", "ip6k", "biomineraliz"), ["MOC_09_PolyP_Osso_Mesenquimal", "MOC_11_PolyP_sem_VTC_Diplonemideos"]),
    (("anticarsia", "bacillus thuringiensis", "bt resistance", "cry1", "vip3", "spodoptera", "hemocyte"), ["MOC_08_Pragas_Agricolas_NEM", "MOC_10_Hemocitos_Intestino_Anticarsia_Bt"]),
]


def obsidian_uri(rel_path: str) -> str:
    clean = str(rel_path or "").lstrip("/").replace("\\", "/")
    if clean.endswith(".md"):
        clean = clean[:-3]
    return f"obsidian://open?vault={quote(VAULT_NAME)}&file={quote(clean)}"


def _read_text_safe(path: Path, max_bytes: int = 32000) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read(max_bytes)
    except Exception:
        return ""


def _extract_title(text: str, fallback: str) -> str:
    m_h1 = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    if m_h1:
        t = re.sub(r"[*_`]+", "", m_h1.group(1)).strip()
        # Remover emoji líder simples para visual limpo
        t = re.sub(r"^[\U0001F300-\U0001FAFF\u2600-\u27BF]+\s*", "", t).strip()
        if t:
            return t
    m_fm = re.search(r'^titulo:\s*"?([^"\n]+)"?', text[:1200], re.MULTILINE)
    if m_fm:
        return m_fm.group(1).strip()
    return fallback.replace("_", " ")


def _extract_pmids_from_text(text: str) -> list[str]:
    pmids = set()
    # De wikilinks tipo [[2026_Autor_43134556_Titulo|...]]
    for m in re.finditer(r"\[\[\d{4}_[^\]|]+?_(\d{7,9})_", text):
        pmids.add(m.group(1))
    # De links pubmed ou dois pontos
    for m in re.finditer(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d{7,9})", text):
        pmids.add(m.group(1))
    return sorted(pmids)


def _extract_wikilinks(text: str) -> list[str]:
    links = []
    seen = set()
    for m in re.finditer(r"\[\[([^\]|#]+)", text):
        name = m.group(1).strip()
        if name and name != "..." and name not in seen:
            seen.add(name)
            links.append(name)
    return links


def indexar_obsidian(vault_path: Path = DEFAULT_VAULT) -> dict:
    """Extrai um índice enxuto e real do cofre LUCHM_Brain para versionamento em data/obsidian_conexoes.json."""
    if not vault_path.exists():
        if OBSIDIAN_CACHE_FILE.exists():
            return json.loads(OBSIDIAN_CACHE_FILE.read_text(encoding="utf-8"))
        return {"vault": VAULT_NAME, "disponivel": False, "mocs": {}, "hipoteses": [], "pontes": [], "experimentos": [], "manuscritos": [], "papers_by_pmid": {}}

    mocs: dict[str, dict] = {}
    atlas_dir = vault_path / "01_Atlas"
    if atlas_dir.exists():
        for md in sorted(atlas_dir.glob("MOC_*.md")):
            txt = _read_text_safe(md, 6000)
            rel = str(md.relative_to(vault_path))
            stem = md.stem
            code_m = re.search(r"MOC_(\d{2})_", stem)
            code = f"P{code_m.group(1)}" if code_m else ""
            mocs[stem] = {
                "id": stem,
                "codigo": code,
                "titulo": _extract_title(txt, stem),
                "path": rel,
                "uri": obsidian_uri(rel),
            }

    hipoteses: list[dict] = []
    hip_dir = vault_path / "03_Conceitos" / "Hipoteses"
    if hip_dir.exists():
        for md in sorted(hip_dir.glob("*.md")):
            txt = _read_text_safe(md, 16000)
            rel = str(md.relative_to(vault_path))
            m_st = re.search(r"^status:\s*([^\n]+)", txt[:1000], re.MULTILINE)
            m_alvos = re.search(r"^alvos_principais:\s*\[([^\]]+)\]", txt[:1200], re.MULTILINE)
            m_prog = re.search(r"^programa:\s*\[([^\]]+)\]", txt[:1200], re.MULTILINE)
            m_perg = re.search(r"##\s*[^\n]*Pergunta[^\n]*\n+(.+?)(?:\n\n|\n---|\n##)", txt, re.DOTALL | re.IGNORECASE)
            alvos = [a.strip() for a in (m_alvos.group(1).split(",") if m_alvos else []) if a.strip()]
            hip_mocs = [l for l in _extract_wikilinks(m_prog.group(1) if m_prog else "") if l.startswith("MOC_")]
            hipoteses.append({
                "id": md.stem,
                "titulo": _extract_title(txt, md.stem),
                "status": m_st.group(1).strip() if m_st else "ativa",
                "mocs": hip_mocs,
                "alvos": alvos[:10],
                "pergunta": re.sub(r"\s+", " ", (m_perg.group(1).strip() if m_perg else ""))[:280],
                "pmids_citados": _extract_pmids_from_text(txt),
                "path": rel,
                "uri": obsidian_uri(rel),
            })

    pontes: list[dict] = []
    pontes_file = vault_path / "03_Conceitos" / "Pontes_Epistemicas_Interprogramas.md"
    if pontes_file.exists():
        txt = _read_text_safe(pontes_file, 24000)
        rel_p = str(pontes_file.relative_to(vault_path))
        sections = re.split(r"\n##\s+", txt)
        for sec in sections[1:]:
            lines = sec.strip().splitlines()
            if not lines:
                continue
            header = re.sub(r"[*_`]+", "", lines[0].strip()).strip()
            body = "\n".join(lines[1:]).strip()
            m_con = re.search(r"\*\*Conexão:\*\*\s*(.+)", body)
            conexao_txt = re.sub(r"[*_`]+", "", (m_con.group(1).strip() if m_con else re.sub(r"\s+", " ", body)[:260])).strip()
            codigos = sorted(set(re.findall(r"\bP\d{2}\b", header)))
            links = _extract_wikilinks(body)
            pontes.append({
                "titulo": header,
                "programas_codigos": codigos,
                "conexao": conexao_txt,
                "pmids_citados": _extract_pmids_from_text(body),
                "hipoteses": [l for l in links if l.startswith("Hipotese_")],
                "pareceres": [l for l in links if "Parecer" in l or "Peer_Review" in l],
                "path": rel_p,
                "uri": obsidian_uri(rel_p),
            })

    experimentos: list[dict] = []
    skip_names = {"readme", "deploy", "instructions", "untitled"}
    exp_dirs = [
        ("experimento", vault_path / "02_Fontes" / "Experimentos"),
        ("analise", vault_path / "02_Fontes" / "Experimentos_e_Analises"),
        ("parecer", vault_path / "02_Fontes" / "Pareceres_Peer_Review"),
    ]
    for kind, dpath in exp_dirs:
        if not dpath.exists():
            continue
        for md in sorted(dpath.glob("*.md")):
            stem_l = md.stem.lower()
            if any(stem_l.startswith(s) for s in skip_names) or "copy of" in stem_l:
                continue
            # Evitar dump legado com hash UUID muito longo sem semântica
            if re.search(r"\b[0-9a-f]{32}\b", stem_l):
                continue
            rel = str(md.relative_to(vault_path))
            txt = _read_text_safe(md, 4000)
            experimentos.append({
                "id": md.stem,
                "tipo": kind,
                "titulo": _extract_title(txt, md.stem),
                "path": rel,
                "uri": obsidian_uri(rel),
            })

    manuscritos: list[dict] = []
    ms_dir = vault_path / "04_Oficina" / "Manuscritos"
    if ms_dir.exists():
        for md in sorted(ms_dir.glob("*.md")):
            stem_l = md.stem.lower()
            if re.search(r"\b[0-9a-f]{32}\b", stem_l) or stem_l in ("ms_v0", "ms_v1"):
                continue
            rel = str(md.relative_to(vault_path))
            txt = _read_text_safe(md, 3000)
            manuscritos.append({
                "id": md.stem,
                "titulo": _extract_title(txt, md.stem),
                "path": rel,
                "uri": obsidian_uri(rel),
            })

    # Indexar 02_Fontes/Papers pelo nome do arquivo (extremamente rápido e sem travar em iCloud)
    papers_by_pmid: dict[str, dict] = {}
    papers_dir = vault_path / "02_Fontes" / "Papers"
    if papers_dir.exists():
        try:
            for name in sorted(os.listdir(papers_dir)):
                if not name.endswith(".md"):
                    continue
                stem = name[:-3]
                m = re.match(r"^\d{4}_[^_]+_(\d{7,9}|10\.[^_]+)_", stem)
                if m:
                    key = m.group(1)
                    rel = f"02_Fontes/Papers/{name}"
                    papers_by_pmid[key] = {
                        "id": stem,
                        "path": rel,
                        "uri": obsidian_uri(rel),
                    }
        except Exception as e:
            print(f"Aviso ao listar Papers no Obsidian: {e}")

    indice = {
        "vault": VAULT_NAME,
        "disponivel": True,
        "atualizado_em": dt.datetime.now().isoformat(timespec="seconds"),
        "resumo": {
            "mocs": len(mocs),
            "hipoteses": len(hipoteses),
            "pontes": len(pontes),
            "experimentos_pareceres": len(experimentos),
            "manuscritos": len(manuscritos),
            "papers_indexados": len(papers_by_pmid),
        },
        "mocs": mocs,
        "hipoteses": hipoteses,
        "pontes": pontes,
        "experimentos": experimentos,
        "manuscritos": manuscritos,
        "papers_by_pmid": papers_by_pmid,
    }
    OBSIDIAN_CACHE_FILE.write_text(json.dumps(indice, ensure_ascii=False, indent=2), encoding="utf-8")
    return indice


def _carregar_interacoes() -> tuple[set[str], set[str], dict[str, list[dict]]]:
    bookmarks: set[str] = set()
    anotados: set[str] = set()
    fichas_by_id: dict[str, list[dict]] = defaultdict(list)
    if not INTERACOES_FILE.exists():
        return bookmarks, anotados, fichas_by_id
    try:
        raw = json.loads(INTERACOES_FILE.read_text(encoding="utf-8"))
        for c in raw.get("catalogo") or []:
            for aid, meta in (c.get("itens") or {}).items():
                if meta:
                    bookmarks.add(str(aid))
        for a in raw.get("anotacoes") or []:
            for aid, dados in (a.get("porArtigo") or {}).items():
                if (dados or {}).get("itens"):
                    anotados.add(str(aid))
        for uid, bloco in (raw.get("leitura") or {}).items():
            for aid, ficha in ((bloco or {}).get("fichas") or {}).items():
                if isinstance(ficha, dict) and any(str(ficha.get(k) or "").strip() for k in ("achado", "limite", "aplica")):
                    anotados.add(str(aid))
                    fichas_by_id[str(aid)].append({**ficha, "autor": uid})
    except Exception:
        pass
    return bookmarks, anotados, fichas_by_id


def _resolver_conexoes_artigo(art: dict, obs: dict) -> dict:
    """Resolve todas as conexões reais e verificadas no cofre LUCHM_Brain para um artigo."""
    aid = str(art.get("_id") or "")
    pmid = str(art.get("pmid") or "").strip()
    programa = (art.get("programa") or "").strip()
    tema = (art.get("tema") or "").strip().lower()
    blob = " ".join([
        str(art.get("titulo") or ""),
        str(art.get("resumo") or ""),
        str(art.get("implicacao") or ""),
        str(art.get("programa") or ""),
        str((art.get("resumo_blocos") or {}).get("resultados") or ""),
    ]).lower()

    mocs_map = obs.get("mocs") or {}
    moc_ids = list(PROGRAMA_TO_MOC.get(programa) or [])
    if not moc_ids:
        moc_ids = list(TEMA_TO_MOC_FALLBACK.get(tema, ["MOC_01_Imunidade_e_Memoria"]))
    for kws, targets in KEYWORD_MOC_RULES:
        if any(k in blob for k in kws):
            for t in targets:
                if t not in moc_ids:
                    moc_ids.append(t)

    mocs_out = [mocs_map[mid] for mid in moc_ids if mid in mocs_map]
    moc_codes = {m.get("codigo") for m in mocs_out if m.get("codigo")}

    # Hipóteses verificadas
    hip_out = []
    hip_citado_direto = False
    for hip in obs.get("hipoteses") or []:
        score_h = 0
        if pmid and pmid in (hip.get("pmids_citados") or []):
            score_h += 10
            hip_citado_direto = True
        if set(hip.get("mocs") or []) & set(moc_ids):
            score_h += 2
        for alvo in hip.get("alvos") or []:
            if len(alvo) >= 4 and alvo.lower() in blob:
                score_h += 2
        if score_h >= 2:
            hip_out.append((score_h, {
                "id": hip["id"],
                "titulo": hip["titulo"],
                "status": hip.get("status", "ativa"),
                "pergunta": hip.get("pergunta", ""),
                "citado_direto": pmid in (hip.get("pmids_citados") or []) if pmid else False,
                "uri": hip["uri"],
            }))
    hip_out.sort(key=lambda x: -x[0])
    hipoteses_final = [x[1] for x in hip_out[:3]]

    # Pontes Epistêmicas Interprogramas
    pontes_out = []
    ponte_citada_direta = False
    for pnt in obs.get("pontes") or []:
        score_p = 0
        if pmid and pmid in (pnt.get("pmids_citados") or []):
            score_p += 10
            ponte_citada_direta = True
        overlap_codes = moc_codes & set(pnt.get("programas_codigos") or [])
        if len(overlap_codes) >= 2:
            score_p += 3
        elif len(overlap_codes) == 1:
            score_p += 1
        # Sinais lexicais específicos das 4 pontes
        titulo_l = pnt.get("titulo", "").lower()
        if "polyp" in titulo_l and any(w in blob for w in ("polyphosphate", "polifosfato", "acidocalcisom", "vtc")):
            score_p += 4
        if "heme" in titulo_l and any(w in blob for w in ("heme", "hemopexin", "trained immunity", "aag2", "ros")):
            score_p += 4
        if "volume em" in titulo_l and any(w in blob for w in ("fib-sem", "sbf-sem", "volume em", "electron", "sporozoite", "vesicle")):
            score_p += 4
        if "lrrp" in titulo_l and any(w in blob for w in ("dengue", "wolbachia", "lrim", "apl1", "vector competence", "arbovir")):
            score_p += 4
        if score_p >= 3:
            pontes_out.append((score_p, {
                "titulo": pnt["titulo"],
                "programas_codigos": pnt.get("programas_codigos") or [],
                "conexao": pnt.get("conexao", ""),
                "citado_direto": pmid in (pnt.get("pmids_citados") or []) if pmid else False,
                "uri": pnt["uri"],
            }))
    pontes_out.sort(key=lambda x: -x[0])
    pontes_final = [x[1] for x in pontes_out[:2]]

    # Experimentos, Análises & Pareceres relacionados (links reais do cofre)
    exps_out = []
    for exp in obs.get("experimentos") or []:
        eid_l = (exp["id"] + " " + exp["titulo"]).lower()
        score_e = 0
        if any(k in blob for k in ("dengue", "arbovir", "zika", "chikungunya", "wolbachia")) and any(k in eid_l for k in ("epidemiologia", "xenovigilancia", "wolbachia", "brt", "arboviroses", "insects")):
            score_e += 3
        if any(k in blob for k in ("plasmodium", "malaria", "malária", "macrofag", "macrófag")) and any(k in eid_l for k in ("plasmovet", "macrofago")):
            score_e += 3
        if any(k in blob for k in ("polyphosphate", "polifosfato", "vtc", "acidocalcisom")) and any(k in eid_l for k in ("polyp", "vtc")):
            score_e += 3
        if any(k in blob for k in ("aedes", "blood meal", "repasto", "hfhs")) and any(k in eid_l for k in ("dina", "mosquito", "blood")):
            score_e += 2
        if any(k in blob for k in ("fib-sem", "sbf-sem", "electron", "microscop")) and any(k in eid_l for k in ("microscopia",)):
            score_e += 3
        if any(k in blob for k in ("spodoptera", "anticarsia", "bt ", "pest")) and any(k in eid_l for k in ("pest", "bt")):
            score_e += 3
        if score_e >= 2:
            exps_out.append((score_e, {
                "id": exp["id"],
                "tipo": exp["tipo"],
                "titulo": exp["titulo"],
                "uri": exp["uri"],
            }))
    exps_out.sort(key=lambda x: -x[0])
    exps_final = [x[1] for x in exps_out[:3]]

    # Nota do paper no cofre (02_Fontes/Papers)
    papers_map = obs.get("papers_by_pmid") or {}
    paper_note = papers_map.get(pmid) or papers_map.get(aid) or None

    return {
        "mocs": mocs_out[:3],
        "hipoteses": hipoteses_final,
        "pontes": pontes_final,
        "experimentos": exps_final,
        "paper_note": paper_note,
        "citado_direto_no_cofre": hip_citado_direto or ponte_citada_direta,
        "total_links": len(mocs_out[:3]) + len(hipoteses_final) + len(pontes_final) + len(exps_final) + (1 if paper_note else 0),
    }


def _pontuar_revisao(art: dict, obs_conn: dict, bookmarks: set[str], anotados: set[str]) -> tuple[float, list[str]]:
    aid = str(art.get("_id") or "")
    pmid = str(art.get("pmid") or "")
    base = float(art.get("score") or 0)
    rev = (art.get("revista") or "").strip()
    bonus = 0.0
    motivos: list[str] = [f"Score LUCHM {base:.0f}"]

    if HIGH_IMPACT_RE.search(rev):
        bonus += 6
        motivos.append(f"Alto impacto ({rev.split(':')[0].strip()})")
    if aid in bookmarks or pmid in bookmarks:
        bonus += 12
        motivos.append("Salvo nos favoritos da equipe")
    if aid in anotados or pmid in anotados:
        bonus += 10
        motivos.append("Com anotação/ficha de bancada")
    if obs_conn.get("citado_direto_no_cofre"):
        bonus += 7
        motivos.append("Citado em Hipótese/Ponte do Obsidian")
    elif obs_conn.get("hipoteses") or obs_conn.get("pontes"):
        bonus += 3
        motivos.append("Conectado ao grafo LUCHM_Brain")
    if obs_conn.get("paper_note"):
        bonus += 2

    blocos = art.get("resumo_blocos") or {}
    densidade = len(str(blocos.get("racional") or "")) + len(str(blocos.get("resultados") or "")) + len(str(blocos.get("implicacoes") or ""))
    if densidade >= 450:
        bonus += 3

    return round(base + bonus, 1), motivos


def _rev_curta(rev: str) -> str:
    r = (rev or "").split(":")[0].replace("(preprint)", "").strip()
    return re.sub(r"^The\s+", "", r) or "PubMed"


def _limpar_texto(s: str, max_len: int = 0) -> str:
    txt = re.sub(r"\s+", " ", str(s or "").strip())
    if max_len and len(txt) > max_len:
        txt = txt[: max_len - 1].rsplit(" ", 1)[0] + "…"
    return txt


def _fmt_data_curta(iso: str) -> str:
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", str(iso or ""))
    if not m:
        return str(iso or "")
    return f"{int(m.group(3))} {MESES_CURTOS[int(m.group(2)) - 1]}"


def _periodo_semana(wk: str) -> tuple[str, str, str]:
    y_s, w_s = wk.split("-W")
    y, w = int(y_s), int(w_s)
    seg = dt.date.fromisocalendar(y, w, 1)
    dom = dt.date.fromisocalendar(y, w, 7)
    rotulo = f"Sem {w:02d} · {_fmt_data_curta(seg.isoformat())} – {_fmt_data_curta(dom.isoformat())} {dom.year}"
    return seg.isoformat(), dom.isoformat(), rotulo


def _nome_mes(ym: str) -> str:
    m = re.match(r"^(\d{4})-(\d{2})$", str(ym or ""))
    if not m:
        return str(ym or "")
    return f"{MESES_EXT[int(m.group(2)) - 1]} de {m.group(1)}"


def _construir_contextualizacao_semana(art: dict, obs_conn: dict, vizinhos: list[dict], motivos: list[str]) -> dict:
    blocos = art.get("resumo_blocos") or {}
    racional = _limpar_texto(blocos.get("racional") or art.get("resumo") or "")
    resultados = _limpar_texto(blocos.get("resultados") or "")
    implicacao = _limpar_texto(blocos.get("implicacoes") or art.get("implicacao") or "")
    faisca = _limpar_texto(blocos.get("faisca_lateral") or art.get("faisca_lateral") or "")

    partes_por_que = []
    if motivos:
        partes_por_que.append(f"Selecionado no funil semanal por: {' · '.join(motivos[:3])}.")
    if obs_conn.get("hipoteses"):
        h0 = obs_conn["hipoteses"][0]
        partes_por_que.append(f"Dialoga diretamente com a hipótese «{h0['titulo']}» no Obsidian.")
    elif obs_conn.get("mocs"):
        partes_por_que.append(f"Ancorado em {obs_conn['mocs'][0]['codigo'] or obs_conn['mocs'][0]['id']} ({obs_conn['mocs'][0]['titulo']}).")

    cruzamento = ""
    if vizinhos:
        v_txt = ", ".join(f"{_rev_curta(v.get('revista', ''))} ({v['_id']})" for v in vizinhos[:2])
        cruzamento = f"Conversa diretamente nesta mesma semana com {v_txt}, fortalecendo a convergência em {art.get('programa', 'linha ativa do LUCHM')}."
    elif obs_conn.get("pontes"):
        cruzamento = f"Aciona a ponte interprogramas «{obs_conn['pontes'][0]['titulo']}» no LUCHM_Brain."

    return {
        "por_que_importa": " ".join(partes_por_que),
        "racional": _limpar_texto(racional, 520),
        "achados": _limpar_texto(resultados, 520) if resultados and resultados != racional else "",
        "implicacao_luchm": _limpar_texto(implicacao, 460),
        "cruzamento_semana": cruzamento,
        "faisca": faisca,
    }


def _construir_discussao_mes(art: dict, obs_conn: dict, vizinhos_mes: list[dict], motivos: list[str]) -> dict:
    blocos = art.get("resumo_blocos") or {}
    racional = _limpar_texto(blocos.get("racional") or art.get("resumo") or "")
    metodo = _limpar_texto(blocos.get("metodologia") or art.get("metodo") or "")
    resultados = _limpar_texto(blocos.get("resultados") or "")
    implicacao = _limpar_texto(blocos.get("implicacoes") or art.get("implicacao") or "")
    faisca = _limpar_texto(blocos.get("faisca_lateral") or art.get("faisca_lateral") or "")

    # Síntese crítica / diálogo com Obsidian
    dialogo_partes = []
    if obs_conn.get("pontes"):
        p0 = obs_conn["pontes"][0]
        dialogo_partes.append(f"Este estudo incide diretamente sobre a ponte epistêmica «{p0['titulo']}» ({'/'.join(p0.get('programas_codigos') or [])}): {p0['conexao']}")
    if obs_conn.get("hipoteses"):
        h0 = obs_conn["hipoteses"][0]
        sufixo = " (já referenciado explicitamente na nota da hipótese no cofre)." if h0.get("citado_direto") else "."
        dialogo_partes.append(f"No plano conceitual do LUCHM, dialoga com «{h0['titulo']}» — {h0['pergunta'] or 'hipótese ativa monitorada pelo grupo'}{sufixo}")
    if obs_conn.get("experimentos"):
        e_nomes = ", ".join(f"«{e['titulo']}»" for e in obs_conn["experimentos"][:2])
        dialogo_partes.append(f"Cruza com registros ativos do cofre: {e_nomes}.")
    if vizinhos_mes:
        v_txt = ", ".join(f"{_rev_curta(v.get('revista', ''))} ({v['_id']})" for v in vizinhos_mes[:2])
        dialogo_partes.append(f"No balanço do mês, converge com {v_txt}.")
    if not dialogo_partes:
        dialogo_partes.append(f"Referência essencial do mês no programa {art.get('programa', 'LUCHM')} ({' · '.join(motivos[:3])}).")

    return {
        "racional": racional,
        "metodologia": metodo,
        "achados": resultados if (resultados and resultados != racional) else "",
        "implicacao_estrategica": implicacao,
        "dialogo_obsidian": " ".join(dialogo_partes),
        "faisca_lateral": faisca,
    }


def _selecionar_com_diversidade(candidatos: list[dict], limite: int, max_por_prog: int) -> tuple[list[dict], list[dict]]:
    """Seleciona até `limite` artigos priorizando score_revisao com teto suave por programa."""
    selecionados: list[dict] = []
    usados: set[str] = set()
    por_prog: Counter[str] = Counter()

    # Passo 1: respeitar teto por programa
    for c in candidatos:
        if len(selecionados) >= limite:
            break
        prog = c["art"].get("programa") or "Outros"
        if por_prog[prog] >= max_por_prog:
            continue
        selecionados.append(c)
        usados.add(c["art"]["_id"])
        por_prog[prog] += 1

    # Passo 2: completar até o limite se sobrarem vagas
    for c in candidatos:
        if len(selecionados) >= limite:
            break
        if c["art"]["_id"] in usados:
            continue
        selecionados.append(c)
        usados.add(c["art"]["_id"])

    restantes = [c for c in candidatos if c["art"]["_id"] not in usados]
    return selecionados, restantes


def _montar_revisoes(edicao: dict, obs: dict) -> dict:
    raw_col = edicao.get("colecao_artigos") or {}
    artigos = [
        a for a in (raw_col.values() if isinstance(raw_col, dict) else raw_col)
        if a.get("programa") != "Aviso Editorial / Retratação"
    ]
    bookmarks, anotados, _ = _carregar_interacoes()

    # Pré-calcular conexões Obsidian e score_revisao uma única vez por artigo
    enriquecidos: list[dict] = []
    for a in artigos:
        obs_conn = _resolver_conexoes_artigo(a, obs)
        score_rev, motivos = _pontuar_revisao(a, obs_conn, bookmarks, anotados)
        iso = str(a.get("visto_em") or a.get("entrou_em") or a.get("data_fonte") or "")[:10]
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", iso):
            continue
        y, m, d = map(int, iso.split("-"))
        ic = dt.date(y, m, d).isocalendar()
        semana_iso = f"{ic.year}-W{ic.week:02d}"
        mes_iso = iso[:7]
        enriquecidos.append({
            "art": a,
            "data": iso,
            "semana": semana_iso,
            "mes": mes_iso,
            "score_revisao": score_rev,
            "motivos": motivos,
            "obsidian": obs_conn,
            "bookmarked": (str(a.get("_id") or "") in bookmarks) or (str(a.get("pmid") or "") in bookmarks),
            "anotado": (str(a.get("_id") or "") in anotados) or (str(a.get("pmid") or "") in anotados),
        })

    # === 1. Revisões Semanais (Filtro Intermediário: 8-10 importantes que não deveriam ter passado) ===
    por_semana: dict[str, list[dict]] = defaultdict(list)
    for item in enriquecidos:
        por_semana[item["semana"]].append(item)

    semanas_out: list[dict] = []
    for wk in sorted(por_semana.keys(), reverse=True):
        todos_wk = por_semana[wk]
        elegiveis = [
            it for it in todos_wk
            if it["art"].get("importancia") == "alta"
            or it["bookmarked"]
            or it["anotado"]
            or it["obsidian"].get("citado_direto_no_cofre")
        ]
        elegiveis.sort(key=lambda x: (-x["score_revisao"], -(x["art"].get("score") or 0), x["data"]))
        limite_wk = 10
        sel_wk, rest_wk = _selecionar_com_diversidade(elegiveis, limite=limite_wk, max_por_prog=3)
        seg, dom, rotulo = _periodo_semana(wk)

        alta_total = sum(1 for it in todos_wk if it["art"].get("importancia") == "alta")
        total_wk = len(todos_wk)
        # Se a semana tiver só artigos `alta` (semanas antigas no Vault), refletir isso claramente
        taxa_filtro = round((1 - len(sel_wk) / max(1, total_wk)) * 100) if total_wk else 0

        # MOCs e Pontes acionadas na semana
        mocs_wk_counter: Counter[str] = Counter()
        mocs_wk_map: dict[str, dict] = {}
        pontes_wk_map: dict[str, dict] = {}
        for it in sel_wk:
            for mc in it["obsidian"]["mocs"]:
                mocs_wk_counter[mc["id"]] += 1
                mocs_wk_map[mc["id"]] = mc
            for pt in it["obsidian"]["pontes"]:
                pontes_wk_map[pt["titulo"]] = pt

        itens_wk = []
        for idx, it in enumerate(sel_wk, 1):
            a = it["art"]
            prog = a.get("programa")
            vizinhos = [
                o["art"] for o in sel_wk
                if o["art"]["_id"] != a["_id"]
                and (o["art"].get("programa") == prog or o["art"].get("tema") == a.get("tema"))
            ]
            itens_wk.append({
                "id": a["_id"],
                "rank": idx,
                "data": it["data"],
                "score": a.get("score") or 0,
                "score_revisao": it["score_revisao"],
                "motivos": it["motivos"],
                "bookmarked": it["bookmarked"],
                "anotado": it["anotado"],
                "contextualizacao": _construir_contextualizacao_semana(a, it["obsidian"], vizinhos, it["motivos"]),
                "obsidian": it["obsidian"],
            })

        top_progs = [p for p, _ in Counter(it["art"].get("programa") or "Outros" for it in sel_wk).most_common(3)]
        panorama_wk = (
            f"Dos {total_wk} artigos registrados na {rotulo} ({alta_total} de alta prioridade), "
            f"este funil selecionou os {len(sel_wk)} que não deveriam ter passado — concentrados em "
            f"{', '.join(top_progs)}."
        )

        semanas_out.append({
            "id": wk,
            "rotulo": rotulo,
            "inicio": seg,
            "fim": dom,
            "funil": {
                "total_triado": total_wk,
                "alta_total": alta_total,
                "selecionados": len(sel_wk),
                "taxa_filtro_pct": taxa_filtro,
                "so_vault": alta_total == total_wk and total_wk > 0,
            },
            "panorama": panorama_wk,
            "mocs_ativos": [mocs_wk_map[mid] for mid, _ in mocs_wk_counter.most_common(5)],
            "pontes_ativas": list(pontes_wk_map.values())[:3],
            "itens": itens_wk,
            "secundarios": [r["art"]["_id"] for r in rest_wk],
        })

    # === 2. Revisões Mensais (Funil Mais Rigoroso: 10 artigos essenciais com discussão aprofundada) ===
    por_mes: dict[str, list[dict]] = defaultdict(list)
    for item in enriquecidos:
        por_mes[item["mes"]].append(item)

    meses_out: list[dict] = []
    for ym in sorted(por_mes.keys(), reverse=True):
        todos_m = por_mes[ym]
        elegiveis_m = [
            it for it in todos_m
            if it["art"].get("importancia") == "alta"
            or it["bookmarked"]
            or it["anotado"]
            or it["obsidian"].get("citado_direto_no_cofre")
        ]
        elegiveis_m.sort(key=lambda x: (-x["score_revisao"], -(x["art"].get("score") or 0), x["data"]))
        limite_m = 10
        sel_m, rest_m = _selecionar_com_diversidade(elegiveis_m, limite=limite_m, max_por_prog=2)

        alta_total_m = sum(1 for it in todos_m if it["art"].get("importancia") == "alta")
        total_m = len(todos_m)
        taxa_filtro_m = round((1 - len(sel_m) / max(1, total_m)) * 100) if total_m else 0

        # Estatísticas e pontes do mês
        mocs_m_counter: Counter[str] = Counter()
        mocs_m_map: dict[str, dict] = {}
        pontes_m_counter: Counter[str] = Counter()
        pontes_m_map: dict[str, dict] = {}
        hips_m_map: dict[str, dict] = {}
        for it in sel_m:
            for mc in it["obsidian"]["mocs"]:
                mocs_m_counter[mc["id"]] += 1
                mocs_m_map[mc["id"]] = mc
            for pt in it["obsidian"]["pontes"]:
                pontes_m_counter[pt["titulo"]] += 1
                pontes_m_map[pt["titulo"]] = pt
            for hp in it["obsidian"]["hipoteses"]:
                hips_m_map[hp["id"]] = hp

        itens_m = []
        for idx, it in enumerate(sel_m, 1):
            a = it["art"]
            prog = a.get("programa")
            vizinhos_m = [
                o["art"] for o in sel_m
                if o["art"]["_id"] != a["_id"]
                and (o["art"].get("programa") == prog or o["art"].get("tema") == a.get("tema"))
            ]
            itens_m.append({
                "id": a["_id"],
                "rank": idx,
                "data": it["data"],
                "score": a.get("score") or 0,
                "score_revisao": it["score_revisao"],
                "motivos": it["motivos"],
                "bookmarked": it["bookmarked"],
                "anotado": it["anotado"],
                "discussao": _construir_discussao_mes(a, it["obsidian"], vizinhos_m, it["motivos"]),
                "obsidian": it["obsidian"],
            })

        top_progs_m = [p for p, _ in Counter(it["art"].get("programa") or "Outros" for it in sel_m).most_common(4)]
        sintese_m = (
            f"Afunilamento mensal de {_nome_mes(ym)}: de {total_m} artigos triados ({alta_total_m} classificados como alta prioridade), "
            f"emergem {len(sel_m)} estudos essenciais que redefinem perguntas, métodos ou decisões de bancada no LUCHM — "
            f"atravessando {', '.join(top_progs_m)} e ativando {len(pontes_m_map)} ponte(s) epistêmica(s) do Obsidian."
        )

        # Média diária aproximada para exibir o funil Diário -> Semana -> Mês
        dias_no_mes = len({it["data"] for it in todos_m}) or 1
        media_dia = round(total_m / dias_no_mes)

        meses_out.append({
            "id": ym,
            "rotulo": _nome_mes(ym),
            "funil": {
                "media_diaria": media_dia,
                "dias_com_captura": dias_no_mes,
                "total_triado": total_m,
                "alta_total": alta_total_m,
                "selecionados": len(sel_m),
                "taxa_filtro_pct": taxa_filtro_m,
                "so_vault": alta_total_m == total_m and total_m > 0,
            },
            "sintese": sintese_m,
            "mocs_ativos": [mocs_m_map[mid] for mid, _ in mocs_m_counter.most_common(6)],
            "pontes_ativas": [pontes_m_map[t] for t, _ in pontes_m_counter.most_common(4)],
            "hipoteses_ativas": list(hips_m_map.values())[:5],
            "itens": itens_m,
            "secundarios": [r["art"]["_id"] for r in rest_m],
        })

    return {
        "gerado_em": dt.datetime.now().isoformat(timespec="seconds"),
        "vault_obsidian": VAULT_NAME,
        "obsidian_resumo": obs.get("resumo") or {},
        "semanas": semanas_out,
        "meses": meses_out,
    }


def main():
    if not EDICAO_FILE.exists():
        print(f"❌ Não encontrado: {EDICAO_FILE}")
        sys.exit(1)

    obs = indexar_obsidian(DEFAULT_VAULT)
    edicao = json.loads(EDICAO_FILE.read_text(encoding="utf-8"))
    revisoes = _montar_revisoes(edicao, obs)

    tmp = REVISOES_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(revisoes, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, REVISOES_FILE)

    print(
        f"✅ Revisões geradas em {REVISOES_FILE.name}: "
        f"{len(revisoes['semanas'])} semanas, {len(revisoes['meses'])} meses | "
        f"Obsidian ({obs.get('resumo', {})})"
    )


if __name__ == "__main__":
    main()
