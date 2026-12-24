"""Onde o JSON fica: arquivo local ou repositório privado no GitHub."""
from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path

import requests


class Conflito(Exception):
    """O arquivo mudou em outro aparelho desde que foi carregado."""


def para_json(dados: dict) -> str:
    return json.dumps(dados, ensure_ascii=False, indent=2)


class ArquivoLocal:
    nome = "arquivo local"
    persistente = False  # no Render gratuito o disco é apagado

    def __init__(self, caminho: str = "dados.json"):
        self.caminho = Path(caminho)

    def carregar(self):
        if not self.caminho.exists():
            return None, None
        texto = self.caminho.read_text(encoding="utf-8")
        # Versão baseada no conteúdo no processo atual para detectar edição externa.
        return json.loads(texto), str(hash(texto))

    def salvar(self, dados: dict, versao):
        _, atual = self.carregar()
        if atual != versao:
            raise Conflito
        # Escrita atômica: grava em arquivo temporário e substitui de uma vez.
        tmp = self.caminho.with_suffix(".tmp")
        tmp.write_text(para_json(dados), encoding="utf-8")
        tmp.replace(self.caminho)
        return self.carregar()[1]


class GitHub:
    nome = "GitHub (repositório privado)"
    persistente = True

    def __init__(self, token: str, repo: str, caminho: str = "dados.json"):
        self.repo_url = f"https://api.github.com/repos/{repo}"
        self.url = f"{self.repo_url}/contents/{caminho}"
        self.h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}

    def _exigir_privado(self):
        # Evita gravar dados financeiros pessoais em um repositório público por engano.
        r = requests.get(self.repo_url, headers=self.h, timeout=20)
        r.raise_for_status()
        if not r.json().get("private"):
            raise RuntimeError("O repositório de dados é PÚBLICO. Torne-o privado antes de usar.")

    def carregar(self):
        self._exigir_privado()
        r = requests.get(self.url, headers=self.h, timeout=20)
        if r.status_code == 404:
            return None, None
        r.raise_for_status()
        j = r.json()
        return json.loads(base64.b64decode(j["content"]).decode("utf-8")), j["sha"]

    def salvar(self, dados: dict, versao):
        self._exigir_privado()
        corpo = {"message": "Atualiza finanças",
                 "content": base64.b64encode(para_json(dados).encode()).decode()}
        if versao:
            corpo["sha"] = versao
        r = requests.put(self.url, headers=self.h, json=corpo, timeout=20)
        # 409/422 indicam SHA desatualizado (outro aparelho salvou antes).
        if r.status_code in (409, 422):
            raise Conflito
        r.raise_for_status()
        return r.json()["content"]["sha"]


def nome_repo(valor: str) -> str:
    """Aceita dono/nome, URL https ou endereço git@, com ou sem .git."""
    v = valor.strip().rstrip("/").removesuffix(".git")
    return re.sub(r"^(https?://github\.com/|git@github\.com:)", "", v)


def criar():
    """Usa GitHub se GITHUB_TOKEN e GITHUB_REPO estiverem definidos; caso contrário, arquivo local."""
    token, repo = os.getenv("GITHUB_TOKEN"), os.getenv("GITHUB_REPO")
    if token and repo:
        return GitHub(token.strip(), nome_repo(repo), os.getenv("GITHUB_PATH", "dados.json"))
    return ArquivoLocal(os.getenv("DADOS_PATH", "dados.json"))
