const GH_OWNER = "fabiomg-pixel";
const GH_REPO = "bancada-comentada";
const GH_IMPORTADOS_PATH = "data/importados.json";

const PROGRAMA_TO_MOC = {
  "Repasto Sanguíneo HFHS & Metabolismo do Vetor": ["[[MOC_02_Alimentacao_Sanguinea_Aedes]]"],
  "Imunidade de Vetores & RNAi": ["[[MOC_01_Imunidade_e_Memoria]]", "[[MOC_06_Xenovigilancia]]"],
  "Biologia Celular de Plasmodium & Bloqueio de Transmissão": ["[[MOC_04_PlasmoVet_Malaria]]"],
  "Microscopia Eletrônica de Volume & Bioimagem": ["[[MOC_05_Ultraestrutura_e_Bioimagem]]"],
  "Malária Cerebral & Neuroinflamação": ["[[MOC_04_PlasmoVet_Malaria]]", "[[MOC_01_Imunidade_e_Memoria]]"],
  "Controle de Pragas & Bioinseticidas": ["[[MOC_08_Pragas_Agricolas_NEM]]", "[[MOC_10_Hemocitos_Intestino_Anticarsia_Bt]]"],
  "Polifosfato Inorgânico & Acidocalcisomas": ["[[MOC_09_PolyP_Osso_Mesenquimal]]"],
  "Neurobiologia, Neuropeptídeos & Eixo Intestino-Cérebro": ["[[MOC_07_SNC_Mosquitos]]"],
  "Imunometabolismo & Reprogramação Celular": ["[[MOC_01_Imunidade_e_Memoria]]"],
  "Vigilância Bibliográfica Geral": ["[[MOC_03_Epidemiologia_de_Precisao]]"],
};

const $ = (id) => document.getElementById(id);
let currentUrl = "";

function sanitizeFilename(name) {
  return String(name || "")
    .replace(/[\\/*?:"<>|]/g, "")
    .trim()
    .replace(/\s+/g, "_")
    .slice(0, 80);
}

function yamlEscape(val) {
  return String(val || "").replace(/\\/g, "\\\\").replace(/"/g, "'").replace(/\n/g, " ").trim();
}

function showStatus(msg, isErr = false) {
  const el = $("status-msg");
  el.textContent = msg;
  el.className = "status " + (isErr ? "err" : "ok");
}

/** Executado dentro da aba ativa via chrome.scripting.executeScript */
function extractPageMetadata() {
  const getMeta = (names) => {
    for (const n of names) {
      const el =
        document.querySelector(`meta[name="${n}" i]`) ||
        document.querySelector(`meta[property="${n}" i]`);
      if (el && el.content && el.content.trim()) return el.content.trim();
    }
    return "";
  };

  const getMetaAll = (name) =>
    Array.from(document.querySelectorAll(`meta[name="${name}" i]`))
      .map((el) => (el.content || "").trim())
      .filter(Boolean);

  const url = location.href;
  let titulo =
    getMeta(["citation_title", "dc.title", "og:title"]) ||
    (document.querySelector("h1")?.innerText || "").trim() ||
    document.title;

  let autoresArr = getMetaAll("citation_author");
  if (!autoresArr.length) autoresArr = getMetaAll("dc.creator");
  let autores = autoresArr.slice(0, 6).join(", ");
  if (autoresArr.length > 6) autores += ` … (${autoresArr.length} autores)`;

  let revista = getMeta(["citation_journal_title", "citation_journal_abbrev", "dc.source", "og:site_name"]);
  let pubDate = getMeta(["citation_publication_date", "citation_date", "citation_online_date", "dc.date"]);
  let anoMatch = (pubDate || "").match(/\b(19|20)\d{2}\b/);
  let ano = anoMatch ? anoMatch[0] : String(new Date().getFullYear());

  let doi = getMeta(["citation_doi", "dc.identifier", "prism.doi"]).replace(/^doi:\s*/i, "").replace(/^https?:\/\/doi\.org\//i, "").trim();
  if (!doi || !doi.startsWith("10.")) {
    const m = (document.body.innerText || "").slice(0, 12000).match(/\b(10\.\d{4,9}\/[-._;()/:A-Za-z0-9]+)\b/);
    doi = m ? m[1].replace(/[.,;)]+$/, "") : "";
  }

  let pmid = getMeta(["citation_pmid"]);
  if (!pmid) {
    const pmUrl = url.match(/pubmed\.ncbi\.nlm\.nih\.gov\/(\d+)/i);
    if (pmUrl) pmid = pmUrl[1];
  }

  let resumo =
    getMeta(["citation_abstract", "description", "og:description"]) ||
    (document.querySelector("#eng-abstract, .abstract-content, [id*='abstract' i] p")?.innerText || "").trim();

  // Converter eventuais tags HTML (ex.: The Lancet citation_abstract) para texto limpo
  if (/<[^>]+>/.test(resumo)) {
    resumo = resumo
      .replace(/<h[1-6][^>]*>\s*/gi, "\n**")
      .replace(/\s*<\/h[1-6]>/gi, ":** ")
      .replace(/<\/p>\s*/gi, "\n\n")
      .replace(/<br\s*\/?>/gi, "\n")
      .replace(/<[^>]+>/g, " ")
      .replace(/[ \t]+/g, " ")
      .replace(/\n{3,}/g, "\n\n");
  }
  // Limpar prefixo "Abstract" comum no PubMed
  resumo = resumo.replace(/^abstract\s*[:.-]?\s*/i, "").trim();

  return { url, titulo, autores, revista, ano, doi, pmid, resumo };
}

async function enrichFromCrossRef(doi) {
  try {
    const r = await fetch(`https://api.crossref.org/works/${encodeURIComponent(doi)}`);
    if (!r.ok) return null;
    const j = await r.json();
    const m = j.message || {};
    const title = Array.isArray(m.title) ? m.title[0] : m.title || "";
    const authors = (m.author || [])
      .map((a) => [a.family, a.given ? a.given[0] : ""].filter(Boolean).join(" "))
      .filter(Boolean);
    const autoresStr = authors.length > 6 ? `${authors.slice(0, 5).join(", ")} … (${authors.length} autores)` : authors.join(", ");
    const revista = Array.isArray(m["container-title"]) ? m["container-title"][0] : "";
    const yr =
      m.published?.["date-parts"]?.[0]?.[0] ||
      m["published-print"]?.["date-parts"]?.[0]?.[0] ||
      m["published-online"]?.["date-parts"]?.[0]?.[0] ||
      "";
    const abstract = (m.abstract || "").replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
    return { titulo: title, autores: autoresStr, revista, ano: yr ? String(yr) : "", resumo: abstract };
  } catch {
    return null;
  }
}

async function enrichFromPubMed(pmid) {
  try {
    const r = await fetch(`https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?db=pubmed&id=${encodeURIComponent(pmid)}&retmode=json`);
    if (!r.ok) return null;
    const j = await r.json();
    const doc = j.result?.[pmid];
    if (!doc) return null;
    const authors = (doc.authors || []).map((a) => a.name).filter(Boolean);
    const autoresStr = authors.length > 6 ? `${authors.slice(0, 5).join(", ")} … (${authors.length} autores)` : authors.join(", ");
    const doiObj = (doc.articleids || []).find((x) => x.idtype === "doi");
    const yr = (doc.pubdate || "").match(/\b(19|20)\d{2}\b/)?.[0] || "";
    return {
      titulo: (doc.title || "").replace(/\.$/, ""),
      autores: autoresStr,
      revista: doc.fulljournalname || doc.source || "",
      ano: yr,
      doi: doiObj ? doiObj.value : "",
    };
  } catch {
    return null;
  }
}

function buildObsidianMarkdown(art) {
  const mocs = [...(PROGRAMA_TO_MOC[art.programa] || ["[[MOC_03_Epidemiologia_de_Precisao]]"])];
  const blob = `${art.titulo || ""} ${art.resumo || ""}`.toLowerCase();
  if (/(dengue|arbovir|zika|chikungunya)/.test(blob)) {
    for (const m of ["[[MOC_03_Epidemiologia_de_Precisao]]", "[[MOC_06_Xenovigilancia]]"]) {
      if (!mocs.includes(m)) mocs.push(m);
    }
  }
  const hipoteses = /(dengue|arbovir|zika|chikungunya|burden|suitability)/.test(blob)
    ? ["[[Plano_Cientifico_Missing_Case_Epidemiologia]]"]
    : ["[[...]]"];
  const experimentos = /(dengue|arbovir|zika|chikungunya|burden|suitability)/.test(blob)
    ? ["[[BRT_Training_Validation_Report_Epidemiologia]]", "[[2026-06-30_Guia_Xenovigilancia_Rio_Portos]]", "[[MOC_Zotero_Wolbachia_BRT]]"]
    : ["[[...]]"];
  const pmid = sanitizeFilename(art.pmid || art._id || "importado");
  const primeiroAutor = sanitizeFilename((art.autores || "Autor").split(",")[0].split(" ")[0]);
  const pmidLink = /^\d+$/.test(art.pmid || "") ? `[${art.pmid}](https://pubmed.ncbi.nlm.nih.gov/${art.pmid}/)` : (art.pmid || "—");
  const doiLink = art.doi ? `[${art.doi}](https://doi.org/${art.doi})` : "—";
  const hoje = art.importado_em.slice(0, 10);

  const lines = [
    "---",
    "tipo: paper",
    `pmid: "${yamlEscape(pmid)}"`,
    `doi: "${yamlEscape(art.doi)}"`,
    `titulo: "${yamlEscape(art.titulo)}"`,
    `ano: ${art.ano || new Date().getFullYear()}`,
    `revista: "${yamlEscape(art.revista)}"`,
    `primeiro_autor: "${primeiroAutor}"`,
    `tema: "metodos"`,
    `programa_luchm: "${yamlEscape(art.programa)}"`,
    "score_relevancia: 90.0",
    'prioridade_bancada: "alta"',
    'estagio_bancada: "importado"',
    `edicao_bancada: "${hoje}"`,
    "bookmark_bancada: true",
    'motivo_obsidian: ["importado"]',
    `programa: ${JSON.stringify(mocs)}`,
    "tags: [paper, bancada, importado]",
    "status_leitura: triado",
    "---",
    "",
    "<!-- BANCADA:AUTO:START -->",
    `# ${art.titulo}`,
    "",
    `> **Autores:** ${art.autores || "Desconhecido"}`,
    `> **Periódico:** *${art.revista || "Importação Direta"}* (${art.ano}) | **PMID:** ${pmidLink} | **DOI:** ${doiLink}`,
    `> **Programa LUCHM:** ${art.programa} | **URL:** ${art.url || "—"}`,
    `> **Curadoria:** \`importado\` | **Capturado em:** \`${hoje}\``,
    "",
    "---",
    "",
  ];

  if (art.nota) {
    lines.push("## 🗒️ Nota Rápida na Captura", art.nota, "");
  }
  if (art.resumo) {
    lines.push("## 📄 Resumo / Abstract", art.resumo, "");
  }

  lines.push(
    "<!-- BANCADA:AUTO:END -->",
    "",
    "---",
    "",
    "## 🔗 Conexões com o LUCHM",
    `- **Programas:** ${mocs.join(", ")}`,
    `- **Hipóteses / Projetos:** ${hipoteses.join(", ")}`,
    `- **Experimentos / Análises:** ${experimentos.join(", ")}`,
    "",
    "## 📝 Notas Pessoais",
    ""
  );

  const filename = `${art.ano || new Date().getFullYear()}_${primeiroAutor}_${pmid}_${sanitizeFilename(art.titulo).slice(0, 50)}`;
  return { filename, content: lines.join("\n") };
}

async function pushToBancadaImportados(token, artigo) {
  const url = `https://api.github.com/repos/${GH_OWNER}/${GH_REPO}/contents/${GH_IMPORTADOS_PATH}`;
  let sha = null;
  let remote = { artigos: [], atualizado_em: "", origem: "bancada-chrome-extension" };

  const getRes = await fetch(url, {
    headers: { Authorization: `Bearer ${token}`, Accept: "application/vnd.github.v3+json" },
  });
  if (getRes.ok) {
    const gj = await getRes.json();
    sha = gj.sha;
    try {
      const decoded = decodeURIComponent(escape(atob(gj.content)));
      remote = JSON.parse(decoded);
    } catch {}
  }

  remote.artigos = Array.isArray(remote.artigos) ? remote.artigos : [];
  const idx = remote.artigos.findIndex(
    (x) =>
      (artigo.pmid && x.pmid === artigo.pmid) ||
      (artigo.doi && x.doi === artigo.doi) ||
      (artigo.url && x.url === artigo.url)
  );
  if (idx >= 0) remote.artigos[idx] = { ...remote.artigos[idx], ...artigo };
  else remote.artigos.unshift(artigo);

  remote.atualizado_em = new Date().toISOString();
  remote.origem = "bancada-chrome-extension";

  const body = {
    message: `feat(importados): ${artigo.titulo.slice(0, 60)} [skip ci]`,
    content: btoa(unescape(encodeURIComponent(JSON.stringify(remote, null, 2)))),
    branch: "main",
  };
  if (sha) body.sha = sha;

  const putRes = await fetch(url, {
    method: "PUT",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/vnd.github.v3+json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });
  if (!putRes.ok) {
    const txt = await putRes.text();
    throw new Error(`GitHub ${putRes.status}: ${txt.slice(0, 140)}`);
  }
}

async function init() {
  const stored = await chrome.storage.local.get(["gh_token", "obsidian_vault"]);
  if (stored.gh_token) $("cfg-token").value = stored.gh_token;
  if (stored.obsidian_vault) $("cfg-vault").value = stored.obsidian_vault;
  if (!stored.gh_token) $("cfg-panel").classList.remove("hidden");

  $("btn-cfg").addEventListener("click", () => $("cfg-panel").classList.toggle("hidden"));
  $("btn-save-cfg").addEventListener("click", async () => {
    await chrome.storage.local.set({
      gh_token: $("cfg-token").value.trim(),
      obsidian_vault: $("cfg-vault").value.trim() || "LUCHM_Brain",
    });
    $("cfg-status").textContent = "Salvo ✓";
    setTimeout(() => ($("cfg-status").textContent = ""), 2000);
  });

  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab?.id) throw new Error("Aba ativa indisponível.");
    currentUrl = tab.url || "";

    const [{ result }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: extractPageMetadata,
    });

    const meta = result || { url: currentUrl, titulo: tab.title || "" };
    $("f-titulo").value = meta.titulo || "";
    $("f-autores").value = meta.autores || "";
    $("f-revista").value = meta.revista || "";
    $("f-ano").value = meta.ano || String(new Date().getFullYear());
    $("f-doi").value = meta.doi || "";
    $("f-pmid").value = meta.pmid || "";
    $("f-resumo").value = meta.resumo || "";

    let extra = null;
    if (meta.pmid) {
      $("detect-banner").textContent = `PMID ${meta.pmid} detectado — consultando PubMed…`;
      extra = await enrichFromPubMed(meta.pmid);
    } else if (meta.doi) {
      $("detect-banner").textContent = `DOI ${meta.doi} detectado — consultando CrossRef…`;
      extra = await enrichFromCrossRef(meta.doi);
    }

    if (extra) {
      if (extra.titulo && (!$("f-titulo").value || $("f-titulo").value.length < 12)) $("f-titulo").value = extra.titulo;
      if (extra.autores && !$("f-autores").value) $("f-autores").value = extra.autores;
      if (extra.revista && !$("f-revista").value) $("f-revista").value = extra.revista;
      if (extra.ano) $("f-ano").value = extra.ano;
      if (extra.doi && !$("f-doi").value) $("f-doi").value = extra.doi;
      if (extra.resumo && !$("f-resumo").value) $("f-resumo").value = extra.resumo;
      $("detect-banner").textContent = "✅ Metadados acadêmicos enriquecidos automaticamente.";
    } else {
      $("detect-banner").textContent = meta.doi || meta.pmid ? "✅ Metadados extraídos da página." : "ℹ️ Página capturada (edite se necessário).";
    }
  } catch (err) {
    $("detect-banner").textContent = "⚠️ Não foi possível ler esta aba automaticamente. Preencha manualmente.";
  }

  $("btn-enviar").addEventListener("click", async () => {
    const titulo = $("f-titulo").value.trim();
    if (!titulo) {
      showStatus("Informe ao menos o título do artigo.", true);
      return;
    }

    const doBancada = $("chk-bancada").checked;
    const doObsidian = $("chk-obsidian").checked;
    if (!doBancada && !doObsidian) {
      showStatus("Marque pelo menos um destino (Bancada ou Obsidian).", true);
      return;
    }

    const cfg = await chrome.storage.local.get(["gh_token", "obsidian_vault"]);
    const token = (cfg.gh_token || $("cfg-token").value || "").trim();
    const vault = (cfg.obsidian_vault || $("cfg-vault").value || "LUCHM_Brain").trim();

    const doi = $("f-doi").value.trim();
    const pmid = $("f-pmid").value.trim();
    const artigo = {
      _id: pmid || doi || `imp_${Date.now()}`,
      pmid,
      doi,
      titulo,
      autores: $("f-autores").value.trim(),
      revista: $("f-revista").value.trim(),
      ano: $("f-ano").value.trim() || String(new Date().getFullYear()),
      programa: $("f-programa").value,
      nota: $("f-nota").value.trim(),
      resumo: $("f-resumo").value.trim(),
      url: currentUrl,
      importado_em: new Date().toISOString(),
      importado_por: "fabio-luchm",
    };

    const btn = $("btn-enviar");
    btn.disabled = true;
    const resultados = [];

    try {
      if (doBancada) {
        if (!token) {
          $("cfg-panel").classList.remove("hidden");
          throw new Error("Configure o GitHub Token em ⚙️ para enviar à Bancada Comentada.");
        }
        showStatus("⏳ Enviando para a aba Importados da Bancada Comentada…");
        await pushToBancadaImportados(token, artigo);
        resultados.push("Bancada (aba Importados)");
      }

      if (doObsidian) {
        const { filename, content } = buildObsidianMarkdown(artigo);
        const uri =
          `obsidian://new?vault=${encodeURIComponent(vault)}` +
          `&file=${encodeURIComponent("02_Fontes/Papers/" + filename)}` +
          `&content=${encodeURIComponent(content)}`;
        chrome.tabs.create({ url: uri, active: false });
        resultados.push(`Obsidian (${vault})`);
      }

      showStatus(`✅ Salvo em: ${resultados.join(" + ")}!`);
    } catch (err) {
      showStatus("❌ " + err.message, true);
    } finally {
      btn.disabled = false;
    }
  });
}

document.addEventListener("DOMContentLoaded", init);
