"""
Logger de eventos estruturado (JSONL) -- um evento por linha, com
conversation_id, tipo, timestamp e payload com PII ja mascarada.

Por que JSONL e nao um banco: para o escopo do desafio, JSONL append-only
e trivial de auditar (grep, jq, pandas.read_json(lines=True)) e nao exige
infra extra. Em producao real trocaria por um sink estruturado (ex.:
Postgres/Timescale ou um log shipper), mas o formato dos eventos
continuaria o mesmo.
"""
from __future__ import annotations
import json
import time
import uuid
from pathlib import Path
from .pii import mask_pii, mask_dict

DEFAULT_LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "run.jsonl"


class ConversationLogger:
    def __init__(self, conversation_id: str | None = None, path: Path | None = None):
        self.conversation_id = conversation_id or f"conv_{uuid.uuid4().hex[:8]}"
        self.path = path or DEFAULT_LOG_PATH
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _write(self, event_type: str, **fields):
        record = {
            "event_id": uuid.uuid4().hex[:12],
            "conversation_id": self.conversation_id,
            "event_type": event_type,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime()),
            **fields,
        }
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record

    def message_received(self, sender_role: str, body: str):
        return self._write("message_received", sender_role=sender_role,
                            body=mask_pii(body))

    def message_sent(self, body: str):
        return self._write("message_sent", sender_role="agente", body=body)

    def quote_attempt(self, payload: dict, result_status: str, tentativas: int,
                       erros: list[str], motivo: str | None = None):
        return self._write("quote_attempt",
                            request=mask_dict(payload),
                            status=result_status,
                            tentativas=tentativas,
                            erros=erros,
                            motivo=motivo)

    def handoff(self, motivo: str, resumo: str):
        return self._write("handoff_humano", motivo=motivo, resumo=mask_pii(resumo))

    def conversation_closed(self, outcome: str):
        return self._write("conversation_closed", outcome=outcome)
