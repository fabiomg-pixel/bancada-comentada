#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
gerar_leitura_eleven.py — Leitura do dia da Bancada Comentada, no formato do ElevenReader.

Por que existe: a edição inteira tem cerca de quatro horas de narração, o que inviabiliza a
escuta diária. Este script monta um EPUB com os destaques do dia, dimensionado por orçamento
de palavras para durar o tempo pedido (padrão: 25 minutos a 155 palavras por minuto).

O EPUB é o formato de melhor custo-benefício para o ElevenReader: ele aceita .epub, .pdf,
.txt, .html e .docx, e o EPUB é o único que entrega capítulos navegáveis, título e autor nos
metadados, permitindo pular de artigo em artigo dentro do app.

Seleção: todos os artigos de importância alta do dia entram; os de maior score recebem os
cinco blocos completos, e o orçamento restante é preenchido com versões curtas, primeiro dos
demais altos e depois dos médios. O que não couber é citado por título no fim, para que
nenhum item do dia desapareça sem registro.

Saídas (em leitura/):
  bancada_AAAA-MM-DD.epub   — para jogar direto no ElevenReader
  bancada_AAAA-MM-DD.txt    — mesmo texto em txt, para colar ou conferir
  leitura_atual.epub        — cópia estável do dia mais recente
"""

import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import time
import unicodedata
import uuid
import zipfile

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDICAO_PADRAO = os.path.join(REPO_DIR, "data", "edicao_atual.json")
SAIDA_DIR = os.path.join(REPO_DIR, "leitura")

MESES_PT = ["janeiro", "fevereiro", "março", "abril", "maio", "junho",
            "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]

# Decisão do Fábio em 14/12/2026: a leitura não abre com o apanhado do dia nem fecha com o
# impacto para o laboratório. O que ele quer ouvir é o que não é óbvio de saída — como o
# trabalho conversa com outros do acervo e que história de publicação tem o grupo que assina.
ROTULO_BLOCO = {
    "racional": "Racional",
    "metodologia": "Método",
    "resultados": "Resultados",
}

PARADAS = set("""a o as os um uma uns umas de do da dos das em no na nos nas por para com sem sob sobre
entre ao aos à às e ou que se como mais menos muito pouco este esta estes estas esse essa isso aquilo
seu sua seus suas pelo pela pelos pelas foi ser são está estão tem têm havia após antes durante onde
quando qual quais cujo cuja the and for with from this that these those were was been have has had
their there which while also here study results data using used show shows showed among within into""".split())

# Trocas que evitam leitura truncada em voz alta.
SUBSTITUICOES = [
    (r"\bIC\s*95\s*%", "intervalo de confiança de 95 por cento"),
    (r"\bIU\s*95\s*%", "intervalo de incerteza de 95 por cento"),
    (r"\bIQR\b", "intervalo interquartil"),
    (r"\bvs\.?\s", "versus "),
    (r"\betc\.", "e assim por diante"),
    (r"\bp\s*<\s*0", "p menor que 0"),
    (r"\bp\s*=\s*0", "p igual a 0"),
    (r"\bn\s*=\s*(\d)", r"n igual a \1"),
    (r"(\d)\s*[×x]\s*(\d)", r"\1 vezes \2"),
    (r"~\s*(\d)", r"cerca de \1"),
    (r"(\d)\s*%", r"\1 por cento"),
    (r"\s*\(\s*\)", ""),
]


def sem_emoji(texto: str) -> str:
    saida = []
    for ch in texto:
        cat = unicodedata.category(ch)
        if cat in ("So", "Sk", "Cf") or ord(ch) > 0x2500:
            continue
        saida.append(ch)
    return "".join(saida)


def falavel(texto) -> str:
    """Normaliza um trecho para narração: sem marcação, sem emoji, sem espaço sobrando."""
    t = str(texto or "").strip()
    if not t:
        return ""
    t = re.sub(r"```.*?```", " ", t, flags=re.S)
    t = re.sub(r"^#{1,6}\s*", "", t, flags=re.M)
    t = t.replace("**", "").replace("__", "").replace("`", "")
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)
    t = sem_emoji(t)
    for padrao, troca in SUBSTITUICOES:
        t = re.sub(padrao, troca, t)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def palavras(texto) -> int:
    return len(str(texto or "").split())


def data_extenso(iso: str) -> str:
    try:
        d = dt.date.fromisoformat(iso)
        return f"{d.day} de {MESES_PT[d.month - 1]} de {d.year}"
    except Exception:
        return iso


def primeiro_autor(artigo) -> str:
    aut = artigo.get("autores")
    if isinstance(aut, list) and aut:
        nome = str(aut[0])
    elif isinstance(aut, str) and aut.strip():
        nome = aut.split(";")[0].split(",")[0].strip()
    else:
        return ""
    nome = nome.strip()
    return nome


def fonte_curta(artigo) -> str:
    partes = [p for p in [str(artigo.get("revista") or "").strip(),
                          str(artigo.get("ano") or "").strip()] if p]
    autor = primeiro_autor(artigo)
    if autor:
        partes.insert(0, f"{autor} e colaboradores")
    return ", ".join(partes)


def termos(texto):
    palavras_ = re.findall(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\-]{4,}", str(texto or "").lower())
    return {p for p in palavras_ if p not in PARADAS}


def autor_senior(artigo):
    """O último autor nomeado na string de autores da revista ('A, B, … Brady OJ (14 autores)')."""
    bruto = str(artigo.get("autores") or "")
    bruto = re.sub(r"\(\s*\d+\s*autor[^)]*\)", "", bruto).strip()
    partes = [p.strip() for p in re.split(r"[…,;]", bruto) if p.strip()]
    return partes[-1] if partes else ""


def sobrenome(nome):
    n = str(nome or "").strip()
    return n.split()[0] if n else ""


def conexoes(artigo, acervo, maximo=2):
    """Trabalhos do próprio acervo que tocam o mesmo problema, por sobreposição de termos."""
    base = termos(f"{artigo.get('titulo')} {artigo.get('resumo')}")
    if len(base) < 4:
        return []
    pontuados = []
    for outro in acervo:
        if outro is artigo or str(outro.get("_id")) == str(artigo.get("_id")):
            continue
        comum = base & termos(f"{outro.get('titulo')} {outro.get('resumo')}")
        if len(comum) < 3:
            continue
        nota = len(comum) + (2 if str(outro.get("tema")) == str(artigo.get("tema")) else 0)
        nota += 1 if str(outro.get("programa")) and str(outro.get("programa")) == str(artigo.get("programa")) else 0
        pontuados.append((nota, len(comum), outro))
    pontuados.sort(key=lambda t: (-t[0], -t[1]))
    return [o for _, _, o in pontuados[:maximo]]


def texto_conexoes(artigo, acervo):
    vizinhos = conexoes(artigo, acervo)
    if not vizinhos:
        return ""
    trechos = []
    for v in vizinhos:
        quando = str(v.get("entrou_em") or "")
        rotulo = f", que entrou no acervo em {data_extenso(quando)}" if quando else ""
        resumo = falavel(v.get("resumo"))
        if resumo:
            primeira = re.split(r"(?<=[.!?])\s+", resumo)[0]
            if palavras(primeira) > 45:
                primeira = " ".join(primeira.split()[:45]) + "."
        else:
            primeira = ""
        revista = str(v.get("revista") or "").rstrip(". ")
        titulo_v = falavel(v.get("titulo")).rstrip(". ")
        cabeca = ", ".join([p for p in [titulo_v, revista, str(v.get("ano") or "")] if p])
        trechos.append(f"{cabeca}{rotulo}. {primeira}".strip())
    return "Conexões no acervo. " + " ".join(trechos)


def _json_pubmed(url, tempo_limite):
    """Uma chamada ao E-utilities, com uma repetição: sem chave de API o NCBI corta acima de
    três pedidos por segundo, e a leitura do dia faz dois por artigo."""
    import urllib.request
    for tentativa in (0, 1):
        try:
            with urllib.request.urlopen(url, timeout=tempo_limite) as r:
                return json.loads(r.read().decode())
        except Exception:
            if tentativa:
                return None
            time.sleep(1.0)
    return None


def historico_pubmed(artigo, tempo_limite=12):
    """Histórico de publicação do grupo, pelo autor sênior, direto do PubMed.

    Sem desambiguação de homônimos: o texto diz isso. Qualquer falha de rede devolve vazio,
    porque uma leitura sem esta seção é melhor do que uma leitura com história inventada.
    """
    import urllib.parse

    senior = autor_senior(artigo)
    if not senior or len(senior.split()) < 2:
        return ""
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
    busca = urllib.parse.urlencode({"db": "pubmed", "term": f"{senior}[Author]", "retmax": "8",
                                    "sort": "pub_date", "retmode": "json"})
    dados = _json_pubmed(base + "esearch.fcgi?" + busca, tempo_limite)
    if not dados:
        return ""
    res = dados.get("esearchresult") or {}
    try:
        total = int(res.get("count") or 0)
    except ValueError:
        total = 0
    ids = [i for i in (res.get("idlist") or []) if i != str(artigo.get("pmid"))][:3]
    # Nome comum demais: atribuir dezenas de milhares de trabalhos a "o grupo" seria falso.
    if not total or not ids or total > 1500:
        return ""
    time.sleep(0.4)
    resumo = urllib.parse.urlencode({"db": "pubmed", "id": ",".join(ids), "retmode": "json"})
    sdados = _json_pubmed(base + "esummary.fcgi?" + resumo, tempo_limite)
    if not sdados:
        return ""
    registros = sdados.get("result") or {}
    linhas, anos = [], []
    for i in ids:
        rec = registros.get(i) or {}
        titulo = falavel(rec.get("title")).rstrip(". ")
        fonte = str(rec.get("source") or "").rstrip(". ")
        ano = str(rec.get("pubdate") or "")[:4]
        if not titulo:
            continue
        if ano:
            anos.append(ano)
        linhas.append(", ".join([p for p in [titulo, f"em {fonte}" if fonte else "", ano] if p]))
    if not linhas:
        return ""
    if anos:
        faixa = f" de {min(anos)}" if min(anos) == max(anos) else f" entre {min(anos)} e {max(anos)}"
    else:
        faixa = ""
    return (f"História do grupo. O autor sênior é {senior}, com {total} trabalhos indexados no PubMed "
            f"sob esse nome, sem desambiguação de homônimos. Os anteriores mais recentes{faixa}: "
            + "; ".join(linhas) + ".")


def blocos_do_artigo(artigo):
    rb = artigo.get("resumo_blocos")
    if isinstance(rb, dict):
        return rb
    return {}


def texto_longo(artigo):
    """Capítulo completo: racional, método e resultados. Sem implicação para a bancada."""
    rb = blocos_do_artigo(artigo)
    paragrafos = []
    for chave, rotulo in ROTULO_BLOCO.items():
        corpo = falavel(rb.get(chave))
        if corpo:
            paragrafos.append(f"{rotulo}. {corpo}")
    if not paragrafos:
        resumo = falavel(artigo.get("resumo") or artigo.get("resumo_original"))
        if resumo:
            paragrafos.append(resumo)
    return paragrafos


def texto_curto(artigo, limite=80):
    """Menção rápida: o essencial em um parágrafo."""
    base = falavel(artigo.get("resumo") or "")
    if not base:
        rb = blocos_do_artigo(artigo)
        base = falavel(rb.get("resultados") or rb.get("racional") or artigo.get("resumo_original"))
    palavras_base = base.split()
    if len(palavras_base) > limite:
        base = " ".join(palavras_base[:limite]).rstrip(" ,;:") + "."
    return [base] if base else []


def selecionar(artigos_do_dia, orcamento_palavras):
    """Distribui o orçamento: completos primeiro, depois curtos, resto só por título."""
    ordenados = sorted(
        artigos_do_dia,
        key=lambda a: ({"alta": 0, "media": 1, "baixa": 2}.get(a.get("importancia"), 3),
                       -float(a.get("score") or 0)),
    )
    altos = [a for a in ordenados if a.get("importancia") == "alta"]
    medios = [a for a in ordenados if a.get("importancia") == "media"]

    completos, curtos, restantes = [], [], []
    gasto = 0
    for artigo in altos:
        corpo = texto_longo(artigo)
        custo = sum(palavras(p) for p in corpo) + 130  # sobra para conexões e história do grupo
        if corpo and gasto + custo <= orcamento_palavras * 0.82:
            completos.append((artigo, corpo))
            gasto += custo
        else:
            restantes.append(artigo)

    fila = restantes + medios
    restantes = []
    for artigo in fila:
        corpo = texto_curto(artigo)
        custo = sum(palavras(p) for p in corpo) + 15
        if corpo and gasto + custo <= orcamento_palavras:
            curtos.append((artigo, corpo))
            gasto += custo
        else:
            restantes.append(artigo)
    return completos, curtos, restantes, gasto


def montar_capitulos(edicao, minutos, ppm, sem_rede=False):
    data_iso = str(edicao.get("edicao", {}).get("data") or dt.date.today().isoformat())
    colecao = edicao.get("colecao_artigos") or {}
    do_dia = [a for a in colecao.values() if a.get("entrou_em") == data_iso]
    if not do_dia:
        return None, data_iso, {}

    orcamento = max(600, int(minutos * ppm) - 120)
    completos, curtos, restantes, gasto = selecionar(do_dia, orcamento)

    acervo = list(colecao.values())
    capitulos = []

    for i, (artigo, corpo) in enumerate(completos, start=1):
        titulo = falavel(artigo.get("titulo")) or "Sem título"
        fonte = fonte_curta(artigo)
        intro = f"{titulo}." + (f" {fonte}." if fonte else "")
        extras = [t for t in (texto_conexoes(artigo, acervo),
                              "" if sem_rede else historico_pubmed(artigo)) if t]
        capitulos.append((f"{i}. {titulo}", [intro] + corpo + extras))

    if curtos:
        paragrafos = ["Menções rápidas. O que mais entrou hoje, em uma passada."]
        for artigo, corpo in curtos:
            titulo = falavel(artigo.get("titulo")) or "Sem título"
            fonte = fonte_curta(artigo)
            cabecalho = f"{titulo}." + (f" {fonte}." if fonte else "")
            paragrafos.append(cabecalho + " " + " ".join(corpo))
        capitulos.append(("Menções rápidas", paragrafos))

    if restantes:
        lista = "; ".join(falavel(a.get("titulo")) for a in restantes[:25])
        capitulos.append((
            "Também entraram hoje",
            [f"Mais {len(restantes)} trabalhos entraram na edição sem espaço nesta leitura. "
             f"Estão na revista, por título: {lista}."],
        ))

    refs = []
    for artigo, _ in completos + curtos:
        doi = str(artigo.get("doi") or "").strip()
        pmid = str(artigo.get("pmid") or "").strip()
        ident = f"DOI {doi}" if doi else (f"PMID {pmid}" if pmid else "")
        linha = falavel(artigo.get("titulo"))
        fonte = fonte_curta(artigo)
        if fonte:
            linha += f". {fonte}"
        if ident:
            linha += f". {ident}"
        refs.append(linha + ".")
    if refs:
        capitulos.append(("Referências", ["Referências dos trabalhos citados."] + refs))

    corpo_palavras = sum(palavras(p) for nome, ps in capitulos
                         for p in ps if nome != "Referências")
    stats = {
        "artigos_dia": len(do_dia),
        "completos": len(completos),
        "curtos": len(curtos),
        "restantes": len(restantes),
        "palavras": corpo_palavras,
    }
    stats["minutos_estimados"] = round(corpo_palavras / ppm, 1)
    return capitulos, data_iso, stats


def escrever_epub(caminho, titulo, autor, idioma, capitulos):
    uid = "urn:uuid:" + str(uuid.uuid4())
    agora = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def pagina(nome, corpo_html):
        return (f'<?xml version="1.0" encoding="utf-8"?>\n'
                f'<!DOCTYPE html>\n<html xmlns="http://www.w3.org/1999/xhtml" '
                f'xmlns:epub="http://www.idpf.org/2007/ops" lang="{idioma}" xml:lang="{idioma}">\n'
                f'<head><meta charset="utf-8"/><title>{html.escape(nome)}</title></head>\n'
                f'<body>{corpo_html}</body></html>\n')

    arquivos = []
    for i, (nome, paragrafos) in enumerate(capitulos, start=1):
        corpo = f"<h1>{html.escape(nome)}</h1>\n" + "\n".join(
            f"<p>{html.escape(p)}</p>" for p in paragrafos if p.strip())
        arquivos.append((f"cap{i:02d}.xhtml", nome, pagina(nome, corpo)))

    itens = "\n".join(
        f'    <item id="c{i}" href="{a[0]}" media-type="application/xhtml+xml"/>'
        for i, a in enumerate(arquivos, start=1))
    spine = "\n".join(f'    <itemref idref="c{i}"/>' for i in range(1, len(arquivos) + 1))
    opf = f'''<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="pub-id">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="pub-id">{uid}</dc:identifier>
    <dc:title>{html.escape(titulo)}</dc:title>
    <dc:creator>{html.escape(autor)}</dc:creator>
    <dc:language>{idioma}</dc:language>
    <meta property="dcterms:modified">{agora}</meta>
  </metadata>
  <manifest>
    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>
{itens}
  </manifest>
  <spine toc="ncx">
{spine}
  </spine>
</package>
'''
    nav_itens = "\n".join(
        f'      <li><a href="{a[0]}">{html.escape(a[1])}</a></li>' for a in arquivos)
    nav = pagina("Sumário",
                 f'<nav epub:type="toc" id="toc"><h1>Sumário</h1>\n<ol>\n{nav_itens}\n</ol></nav>')
    pontos = "\n".join(
        f'    <navPoint id="n{i}" playOrder="{i}"><navLabel><text>{html.escape(a[1])}</text></navLabel>'
        f'<content src="{a[0]}"/></navPoint>'
        for i, a in enumerate(arquivos, start=1))
    ncx = f'''<?xml version="1.0" encoding="utf-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <head><meta name="dtb:uid" content="{uid}"/></head>
  <docTitle><text>{html.escape(titulo)}</text></docTitle>
  <navMap>
{pontos}
  </navMap>
</ncx>
'''
    container = ('<?xml version="1.0" encoding="utf-8"?>\n'
                 '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
                 '  <rootfiles><rootfile full-path="OEBPS/content.opf" '
                 'media-type="application/oebps-package+xml"/></rootfiles>\n</container>\n')

    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    with zipfile.ZipFile(caminho, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip",
                   compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", container, zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/content.opf", opf, zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/nav.xhtml", nav, zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/toc.ncx", ncx, zipfile.ZIP_DEFLATED)
        for nome_arq, _, conteudo in arquivos:
            z.writestr("OEBPS/" + nome_arq, conteudo, zipfile.ZIP_DEFLATED)


def main():
    ap = argparse.ArgumentParser(description="Gera a leitura do dia em EPUB para o ElevenReader.")
    ap.add_argument("--edicao", default=EDICAO_PADRAO)
    ap.add_argument("--saida", default=SAIDA_DIR)
    ap.add_argument("--minutos", type=float, default=25.0)
    ap.add_argument("--ppm", type=float, default=155.0, help="palavras por minuto da narração")
    ap.add_argument("--sem-rede", dest="sem_rede", action="store_true",
                    help="não consultar o PubMed: a leitura sai sem a história de publicação dos grupos")
    args = ap.parse_args()

    if not os.path.exists(args.edicao):
        print(f"❌ Edição não encontrada: {args.edicao}", file=sys.stderr)
        sys.exit(1)
    with open(args.edicao, encoding="utf-8") as f:
        edicao = json.load(f)

    capitulos, data_iso, stats = montar_capitulos(edicao, args.minutos, args.ppm, args.sem_rede)
    if not capitulos:
        print(f"⚠️ Nenhum artigo com entrou_em = {data_iso}: leitura não gerada.")
        sys.exit(10)

    titulo = f"Bancada Comentada — {data_extenso(data_iso)}"
    epub = os.path.join(args.saida, f"bancada_{data_iso}.epub")
    escrever_epub(epub, titulo, "LUCHM / PlasmoVet — IBCCF-UFRJ", "pt-BR", capitulos)

    txt = os.path.join(args.saida, f"bancada_{data_iso}.txt")
    with open(txt, "w", encoding="utf-8") as f:
        f.write(titulo + "\n\n")
        for nome, paragrafos in capitulos:
            f.write(nome + "\n\n")
            for p in paragrafos:
                f.write(p + "\n\n")

    estavel = os.path.join(args.saida, "leitura_atual.epub")
    with open(epub, "rb") as orig, open(estavel, "wb") as dest:
        dest.write(orig.read())

    print(f"✅ Leitura de {data_iso}: {stats['completos']} destaques completos, "
          f"{stats['curtos']} menções rápidas, {stats['restantes']} só por título. "
          f"{stats['palavras']} palavras, cerca de {stats['minutos_estimados']} minutos "
          f"sem contar as referências. -> {epub}")


if __name__ == "__main__":
    main()
