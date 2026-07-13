"""
Mascaramento de dados pessoais sensiveis (PII) para logs e qualquer
persistencia. O agente NUNCA precisa de CPF, e-mail, telefone ou placa para
cotar (ver quote-service/app/main.py: QuoteRequest so usa plano_id, idade,
veiculo_ano, cep, data_inicio) -- entao a primeira linha de defesa e
minimizacao: o agente simplesmente nao pergunta por esses dados.

Ainda assim, o lead pode oferece-los espontaneamente no meio da conversa
(o dataset mostra que isso e comum). Este modulo mascara o que aparecer,
antes de qualquer coisa ir para log, storage ou ser reenviada a um LLM
externo em telemetria.
"""
from __future__ import annotations
import re

_CPF = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
_TELEFONE = re.compile(r"(\+?55\s?)?\(?\d{2}\)?\s?9?\d{4}-?\d{4}\b")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PLACA = re.compile(r"\b[A-Za-z]{3}[-\s]?\d[A-Za-z0-9]\d{2}\b")

_PATTERNS = [
    (_CPF, "[CPF_REDACTED]"),
    (_EMAIL, "[EMAIL_REDACTED]"),
    (_TELEFONE, "[TELEFONE_REDACTED]"),
    (_PLACA, "[PLACA_REDACTED]"),
]


def mask_pii(text: str) -> str:
    """Substitui CPF, e-mail, telefone e placa por marcadores. Preserva o
    resto do texto (idade, CEP, marca/modelo do veiculo) pois sao
    necessarios para auditoria e nao identificam a pessoa sozinhos."""
    if not text:
        return text
    out = text
    # email antes de telefone/cpf pra evitar que digitos do dominio colidam
    for pattern, marker in _PATTERNS:
        out = pattern.sub(marker, out)
    return out


def mask_dict(d: dict) -> dict:
    """Aplica mask_pii recursivamente em valores string de um dict (usado
    antes de logar payloads)."""
    out = {}
    for k, v in d.items():
        if isinstance(v, str):
            out[k] = mask_pii(v)
        elif isinstance(v, dict):
            out[k] = mask_dict(v)
        else:
            out[k] = v
    return out
