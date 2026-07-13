"""
Cliente para o quote-service com resiliencia a instabilidade.

Decisao de design: a logica de retry/backoff fica INTEIRAMENTE no codigo,
nao no LLM. O agente (Claude) so ve o resultado FINAL de uma tentativa de
cotacao -- sucesso, recusa de negocio, ou indisponibilidade apos esgotar
o orcamento de retries. Isso evita depender do LLM pra decidir "tento de
novo ou nao", o que seria mais lento, menos previsivel e mais dificil de
auditar.

Politica de retry:
- ate MAX_ATTEMPTS tentativas (default 3)
- timeout por tentativa menor que o QUOTE_SLOW_SECONDS do mock (default 4s
  vs 8s do servico) -- assim uma resposta lenta e tratada como falha
  transiente e re-tentada, em vez de travar o lead esperando
- backoff exponencial com jitter entre tentativas
- apenas 500/502/503/timeout/erro de conexao sao considerados transientes
  e re-tentados. 422 (recusa de negocio) e 400 (payload invalido) retornam
  na hora -- nao adianta tentar de novo, a resposta e deterministica.
"""
from __future__ import annotations
import time
import random
from dataclasses import dataclass, field
from typing import Optional
import requests

MAX_ATTEMPTS = 3
REQUEST_TIMEOUT = 4.0          # segundos por tentativa (< QUOTE_SLOW_SECONDS=8)
BACKOFF_BASE = 0.6             # segundos
BACKOFF_JITTER = 0.3


@dataclass
class QuoteResult:
    status: str                        # "ok" | "recusado" | "invalido" | "indisponivel"
    data: Optional[dict] = None
    motivo: Optional[str] = None
    tentativas: int = 0
    erros: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status == "ok"


def get_quote(base_url: str, payload: dict,
              max_attempts: int = MAX_ATTEMPTS,
              timeout: float = REQUEST_TIMEOUT) -> QuoteResult:
    erros: list[str] = []
    for attempt in range(1, max_attempts + 1):
        try:
            resp = requests.post(f"{base_url}/quote", json=payload, timeout=timeout)
        except requests.exceptions.Timeout:
            erros.append(f"tentativa_{attempt}:timeout")
        except requests.exceptions.RequestException as e:
            erros.append(f"tentativa_{attempt}:conexao:{e.__class__.__name__}")
        else:
            if resp.status_code == 200:
                return QuoteResult("ok", data=resp.json(), tentativas=attempt, erros=erros)
            if resp.status_code == 422:
                motivo = resp.json().get("motivo", "recusado sem detalhe")
                return QuoteResult("recusado", motivo=motivo, tentativas=attempt, erros=erros)
            if resp.status_code == 400:
                motivo = resp.json().get("detalhe", "payload invalido")
                return QuoteResult("invalido", motivo=motivo, tentativas=attempt, erros=erros)
            if resp.status_code in (500, 502, 503):
                erros.append(f"tentativa_{attempt}:http_{resp.status_code}")
            else:
                # status inesperado -- trata como transiente, mas registra
                erros.append(f"tentativa_{attempt}:http_inesperado_{resp.status_code}")

        if attempt < max_attempts:
            sleep_s = BACKOFF_BASE * (2 ** (attempt - 1)) + random.uniform(0, BACKOFF_JITTER)
            time.sleep(sleep_s)

    return QuoteResult("indisponivel",
                        motivo="Servico de cotacao indisponivel apos "
                               f"{max_attempts} tentativas.",
                        tentativas=max_attempts, erros=erros)
