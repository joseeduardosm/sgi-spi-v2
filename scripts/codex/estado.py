"""
===============================================================================
ARQUIVO: estado.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Gerencia o estado persistente da instalação em /var/lib/sgi-codex/estado.json.

RESUMO TÉCNICO:
Lê e escreve um arquivo JSON com o estado de cada etapa (pendente, em_andamento,
concluido, erro), a configuração coletada pelo usuário e o log de cada etapa.
O arquivo fica fora do diretório do projeto para sobreviver rsync e reinstalações.
Permissão 600 (somente root lê) para proteger credenciais armazenadas em config.

NEGÓCIO:
Permite retomar a instalação de onde parou após uma falha ou interrupção.
Re-executar o instalador pula etapas já concluídas automaticamente.

CONTEXTO NO SISTEMA:
Importado por todas as etapas e pelo orquestrador principal.
Nunca deve ser importado por código do SGI em si (somente pelo instalador).
===============================================================================
"""

import json
import os
import stat
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .configuracao import ARQUIVO_ESTADO, DIR_ESTADO

# Estados possíveis de uma etapa
PENDENTE = "pendente"
EM_ANDAMENTO = "em_andamento"
CONCLUIDO = "concluido"
ERRO = "erro"


class Estado:
    """Gerencia a persistência do estado da instalação."""

    def __init__(self):
        # Garante que o diretório existe com permissão restrita
        DIR_ESTADO.mkdir(parents=True, exist_ok=True)
        os.chmod(DIR_ESTADO, stat.S_IRWXU)  # 700 — somente root

        self._dados: dict[str, Any] = self._carregar()

    # ---------------------------------------------------------------------------
    # Carregamento e salvamento
    # ---------------------------------------------------------------------------

    def _carregar(self) -> dict[str, Any]:
        """Carrega o estado do disco; retorna estrutura vazia se não existe."""
        if ARQUIVO_ESTADO.exists():
            try:
                return json.loads(ARQUIVO_ESTADO.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                # Estado corrompido — começa do zero
                return self._estrutura_vazia()
        return self._estrutura_vazia()

    def _estrutura_vazia(self) -> dict[str, Any]:
        return {
            "versao": "1.0",
            "modo": None,           # "producao" ou "homologacao"
            "config": {},           # entradas do usuário + secrets gerados
            "etapas": {},           # estado de cada etapa
            "logs": {},             # log acumulado por etapa
        }

    def salvar(self) -> None:
        """Persiste o estado no disco com permissão 600."""
        ARQUIVO_ESTADO.write_text(
            json.dumps(self._dados, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        os.chmod(ARQUIVO_ESTADO, stat.S_IRUSR | stat.S_IWUSR)  # 600

    # ---------------------------------------------------------------------------
    # Modo (produção / homologação)
    # ---------------------------------------------------------------------------

    @property
    def modo(self) -> str | None:
        return self._dados.get("modo")

    @modo.setter
    def modo(self, valor: str) -> None:
        self._dados["modo"] = valor
        self.salvar()

    @property
    def modo_homologacao(self) -> bool:
        return self.modo == "homologacao"

    # ---------------------------------------------------------------------------
    # Configurações coletadas
    # ---------------------------------------------------------------------------

    def obter_config(self, chave: str, padrao: Any = None) -> Any:
        return self._dados["config"].get(chave, padrao)

    def definir_config(self, chave: str, valor: Any) -> None:
        self._dados["config"][chave] = valor
        self.salvar()

    def definir_configs(self, pares: dict[str, Any]) -> None:
        """Define múltiplas configurações de uma vez."""
        self._dados["config"].update(pares)
        self.salvar()

    # ---------------------------------------------------------------------------
    # Estado das etapas
    # ---------------------------------------------------------------------------

    def estado_etapa(self, nome: str) -> str:
        return self._dados["etapas"].get(nome, PENDENTE)

    def etapa_concluida(self, nome: str) -> bool:
        return self.estado_etapa(nome) == CONCLUIDO

    def etapa_com_erro(self, nome: str) -> bool:
        return self.estado_etapa(nome) == ERRO

    def marcar_inicio(self, nome: str) -> None:
        self._dados["etapas"][nome] = EM_ANDAMENTO
        if nome not in self._dados["logs"]:
            self._dados["logs"][nome] = ""
        self.salvar()

    def marcar_concluido(self, nome: str) -> None:
        self._dados["etapas"][nome] = CONCLUIDO
        self.salvar()

    def marcar_erro(self, nome: str, mensagem: str) -> None:
        self._dados["etapas"][nome] = ERRO
        self.adicionar_log(nome, f"[ERRO] {mensagem}")
        self.salvar()

    def resetar_etapa(self, nome: str) -> None:
        """Reseta uma etapa para permitir nova tentativa."""
        self._dados["etapas"][nome] = PENDENTE
        self._dados["logs"][nome] = ""
        self.salvar()

    # ---------------------------------------------------------------------------
    # Logs por etapa
    # ---------------------------------------------------------------------------

    def adicionar_log(self, nome: str, linha: str) -> None:
        """Adiciona uma linha ao log da etapa (com timestamp)."""
        ts = datetime.now(timezone.utc).strftime("%H:%M:%S")
        entrada = f"[{ts}] {linha}"
        if nome not in self._dados["logs"]:
            self._dados["logs"][nome] = ""
        self._dados["logs"][nome] += entrada + "\n"
        self.salvar()

    def log_etapa(self, nome: str) -> str:
        return self._dados["logs"].get(nome, "")

    # ---------------------------------------------------------------------------
    # Resumo para exibição
    # ---------------------------------------------------------------------------

    def resumo(self) -> dict[str, str]:
        """Retorna dict com estado de cada etapa para exibição."""
        return dict(self._dados["etapas"])

    def resetar_tudo(self) -> None:
        """Apaga todo o estado — força reinicialização completa."""
        self._dados = self._estrutura_vazia()
        self.salvar()
