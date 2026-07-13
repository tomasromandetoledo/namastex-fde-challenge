"""
Tools que o Claude pode chamar durante a conversa. Sao apenas DUAS,
deliberadamente:

1. cotar_seguro   -- unica forma de obter um preco real. O agente NUNCA
                     deve inventar/estimar um premio; se essa tool falhar
                     apos os retries internos, o resultado ja vem marcado
                     como "indisponivel" e a instrucao no result e para
                     encaminhar a um humano, nao tentar de novo por conta
                     propria nem chutar um valor.
2. encaminhar_humano -- sinaliza que a conversa deve ser passada pra um
                     vendedor humano, com motivo estruturado (usado tanto
                     pra tracking/metricas quanto pra decidir prioridade
                     de atendimento).
"""
from __future__ import annotations
from .quote_client import get_quote
from .config import QUOTE_API_URL

TOOLS = [
    {
        "name": "cotar_seguro",
        "description": (
            "Calcula uma cotacao real de seguro auto chamando o servico de "
            "cotacao da AutoSeguro. So chame quando tiver plano_id, idade e "
            "veiculo_ano confirmados pelo lead (cep e data_inicio sao "
            "opcionais, mas melhoram a cotacao). NUNCA invente um preco -- "
            "esta e a UNICA fonte de verdade para valores. Se o resultado "
            "vier com status 'indisponivel', NAO tente adivinhar um preco: "
            "chame encaminhar_humano."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "plano_id": {"type": "string", "enum": ["essencial", "completo", "premium"]},
                "idade": {"type": "integer"},
                "veiculo_ano": {"type": "integer"},
                "cep": {"type": "string", "description": "opcional, formato 00000-000"},
                "data_inicio": {"type": "string", "description": "opcional, YYYY-MM-DD"},
            },
            "required": ["plano_id", "idade", "veiculo_ano"],
        },
    },
    {
        "name": "encaminhar_humano",
        "description": (
            "Encaminha a conversa para um vendedor humano. Use quando: "
            "(a) a cotacao foi recusada por regra de negocio (idade ou "
            "veiculo fora da faixa aceita); (b) o servico de cotacao ficou "
            "indisponivel apos os retries; (c) o lead pede explicitamente "
            "para falar com uma pessoa; (d) o lead esta negociando desconto "
            "ou condicoes fora do que a tool de cotacao oferece; (e) os "
            "dados do lead continuam contraditorios ou incompletos apos "
            "algumas tentativas de esclarecer."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "motivo": {
                    "type": "string",
                    "enum": [
                        "recusa_regra_negocio",
                        "indisponibilidade_infra",
                        "solicitacao_explicita_humano",
                        "negociacao_fora_de_escopo",
                        "dados_inconsistentes",
                    ],
                },
                "resumo": {"type": "string", "description": "Resumo curto do caso pro humano que vai assumir."},
            },
            "required": ["motivo", "resumo"],
        },
    },
]


def dispatch_tool(name: str, tool_input: dict, conv_logger=None) -> dict:
    """Executa a tool e devolve um dict JSON-serializavel que vira o
    tool_result para o Claude. Tambem loga a chamada (para cotar_seguro)."""
    if name == "cotar_seguro":
        payload = {
            "plano_id": tool_input.get("plano_id", "essencial"),
            "idade": tool_input["idade"],
            "veiculo_ano": tool_input["veiculo_ano"],
            "cep": tool_input.get("cep"),
            "data_inicio": tool_input.get("data_inicio"),
        }
        result = get_quote(QUOTE_API_URL, payload)
        if conv_logger:
            conv_logger.quote_attempt(payload, result.status, result.tentativas,
                                       result.erros, result.motivo)
        out = {"status": result.status, "tentativas": result.tentativas}
        if result.data:
            out["cotacao"] = result.data
        if result.motivo:
            out["motivo"] = result.motivo
        if result.status == "indisponivel":
            out["instrucao"] = ("Nao invente um preco. Peca desculpas pela instabilidade "
                                 "tecnica e chame encaminhar_humano com motivo="
                                 "'indisponibilidade_infra'.")
        elif result.status == "recusado":
            out["instrucao"] = ("Explique o motivo da recusa com transparencia e chame "
                                 "encaminhar_humano com motivo='recusa_regra_negocio' -- "
                                 "so um humano pode avaliar excecao.")
        return out

    if name == "encaminhar_humano":
        if conv_logger:
            conv_logger.handoff(tool_input.get("motivo", "nao_especificado"),
                                 tool_input.get("resumo", ""))
        return {"status": "encaminhado", "motivo": tool_input.get("motivo")}

    return {"status": "erro", "detalhe": f"tool desconhecida: {name}"}
