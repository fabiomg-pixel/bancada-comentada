# Extensão Chrome / Dia — Bancada Comentada → Obsidian

Extensão Manifest V3 para capturar qualquer artigo científico (PubMed, bioRxiv, Nature, Science, Cell, ScienceDirect, etc.) com 1 clique e enviar simultaneamente para:
1. **Bancada Comentada (aba `Importados`)** via `data/importados.json` no GitHub.
2. **Obsidian (`LUCHM_Brain/02_Fontes/Papers/`)** imediatamente via URI `obsidian://new` (e mantido em sincronia não-destrutiva pelo `scripts/sync_obsidian.py`).

## Instalação no Dia (ou Chrome)

1. Abra `chrome://extensions` no Dia.
2. Ative o **Modo do desenvolvedor** (canto superior direito).
3. Clique em **Carregar sem compactação** (*Load unpacked*).
4. Selecione a pasta:
   `/Users/fabiogomes/.gemini/antigravity/scratch/bancada-comentada/extension`
5. Fixe o ícone na barra do navegador.

## Primeira configuração

1. Clique no ícone da extensão → **⚙️**.
2. Cole seu **GitHub Personal Access Token** (com permissão `repo` ou `contents:write` no repo `bancada-comentada`) e clique em **Salvar configurações**.
3. Pronto: a partir daí, abrir qualquer artigo e clicar em **Salvar artigo** alimenta os dois destinos de uma vez.
