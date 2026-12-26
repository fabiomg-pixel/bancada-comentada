#!/usr/bin/env python3
"""
sync_second_brain_auto.py — Alimentação automática do Second Brain (Obsidian + Logseq)
a partir da edição remota da Bancada Comentada publicada pelo GitHub Actions.

Projetado para rodar sem intervenção humana (ex.: via vault_manutencao.py / launchd):
1. Tenta atualizar o repositório local com `git pull --ff-only origin main`.
   - Se offline ou se houver alterações locais não commitadas, registra aviso e segue
     com o que já estiver disponível (sem sobrescrever trabalho local).
2. Executa `sync_obsidian.py` de forma não-destrutiva para incorporar artigos
   essenciais (`alta`), bookmarks, anotações e fichas ao `LUCHM_Brain` (Obsidian).
3. Executa `sync_lab.py` para atualizar o Second Brain (Logseq), se presente.
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_DIR / "scripts"
DEFAULT_VAULT = Path("/Users/fabiogomes/Documents/LUCHM_Brain")
DEFAULT_LOGSEQ = Path.home() / "second-brain"


def run_cmd(args: list[str], cwd: Path = REPO_DIR, timeout: int = 120) -> tuple[int, str, str]:
    try:
        res = subprocess.run(
            args,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return res.returncode, res.stdout.strip(), res.stderr.strip()
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout após {timeout}s"
    except Exception as exc:
        return 1, "", str(exc)


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync automático Git -> Obsidian (LUCHM_Brain) & Logseq")
    parser.add_argument("--dry-run", action="store_true", help="Simula o sync no Obsidian sem gravar arquivos")
    parser.add_argument("--no-commit", action="store_true", help="Não faz commit no Obsidian Vault")
    parser.add_argument("--skip-pull", action="store_true", help="Não executa git pull antes do sync")
    args = parser.parse_args()

    print("[Bancada Sync] Iniciando sincronização remota -> Second Brain...")

    # 1. Atualizar repositório local a partir do GitHub (onde o Actions publica a edição diária)
    if not args.skip_pull:
        rc, out, err = run_cmd(["git", "pull", "--ff-only", "origin", "main"], timeout=60)
        if rc == 0:
            resumo_pull = out.splitlines()[-1] if out else "atualizado"
            print(f"[Bancada Sync] git pull: {resumo_pull}")
        else:
            print(f"[Bancada Sync] ⚠️ git pull não aplicou (rc={rc}): {err or out}")
            print("[Bancada Sync] Prosseguindo com os dados locais disponíveis.")

    # 2. Sincronizar artigos essenciais, bookmarks, anotações e fichas -> Obsidian (LUCHM_Brain)
    sync_obs = SCRIPTS_DIR / "sync_obsidian.py"
    if sync_obs.exists() and DEFAULT_VAULT.exists():
        cmd = [sys.executable, str(sync_obs)]
        if args.dry_run:
            cmd.append("--dry-run")
        if args.no_commit:
            cmd.append("--no-commit")
        rc, out, err = run_cmd(cmd, timeout=180)
        if out:
            for line in out.splitlines():
                print(f"[Bancada Sync] {line}")
        if rc != 0:
            print(f"[Bancada Sync] ⚠️ sync_obsidian.py retornou rc={rc}: {err}")
    else:
        print("[Bancada Sync] Obsidian (LUCHM_Brain) ou sync_obsidian.py ausente; etapa pulada.")

    # 3. Sincronizar Logseq (~/second-brain), se presente e não for dry-run
    sync_lab = SCRIPTS_DIR / "sync_lab.py"
    if not args.dry_run and sync_lab.exists() and DEFAULT_LOGSEQ.exists():
        rc, out, err = run_cmd([sys.executable, str(sync_lab)], timeout=120)
        if rc == 0:
            print("[Bancada Sync] ✅ Logseq (second-brain) sincronizado.")
        else:
            print(f"[Bancada Sync] ⚠️ sync_lab.py retornou rc={rc}: {err or out}")

    print("[Bancada Sync] Concluído.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
