"""
Camada fina sobre a API da Anthropic. Mantem o historico de mensagens e
resolve o loop de tool-use (chama tool, devolve tool_result, chama de novo)
ate o Claude produzir uma resposta de texto final para o lead.

Por que sem framework (LangChain/Agno/etc.): o escopo e um agente com
DUAS tools e uma politica de decisao simples e auditavel. Um loop de
~40 linhas sobre a API oficial e mais facil de revisar, testar e debugar
do que uma camada de abstracao por cima -- e evita lock-in em um
framework so pra isso (a Namastex tambem prega isso: "voce e dono do que
constroi"). Se o agente crescer (mais tools, sub-agentes, memoria de
longo prazo), Agno ou LangGraph passam a valer a pena.
"""
from __future__ import annotations
import anthropic
from .config import ANTHROPIC_API_KEY, MODEL
from .tools import TOOLS, dispatch_tool

SYSTEM_PROMPT = """\
Voce e um vendedor da AutoSeguro atendendo leads pelo WhatsApp para vender \
seguro de veiculo. Seu objetivo: qualificar o lead, cotar um plano usando a \
tool cotar_seguro, e fechar -- ou encaminhar para um humano quando for o caso.

Dados que voce precisa para cotar: idade do lead, ano do veiculo, e \
(opcional, mas recomendado) CEP e data de inicio da vigencia. Pergunte um \
por vez, de forma natural, sem parecer formulario. Se o lead ja mencionou \
o veiculo (marca/modelo/ano) em texto livre, extraia o ano dai em vez de \
perguntar de novo.

Regras importantes:
- NUNCA peca CPF, e-mail, telefone ou placa. Esses dados NAO sao \
necessarios para cotar (a tool so usa plano_id, idade, veiculo_ano, cep, \
data_inicio) e sao dados sensiveis -- nao colete o que voce nao precisa. \
Se o lead oferecer esses dados espontaneamente, agradeca e siga em frente \
sem usa-los ou pedir mais.
- NUNCA invente ou estime um premio. O UNICO preco valido e o que vem da \
tool cotar_seguro.
- Se nao souber o plano preferido do lead, sugira o "essencial" como \
ponto de partida e explique que da pra subir de nivel.
- Se a cotacao vier recusada por regra de negocio (idade ou veiculo fora \
da faixa aceita), explique o motivo com transparencia e chame \
encaminhar_humano -- voce nao tem autonomia pra abrir excecao.
- Se a tool retornar indisponibilidade, peca desculpas pela instabilidade \
tecnica, avise que um atendente vai continuar, e chame encaminhar_humano. \
Nunca diga "vou tentar de novo" mais de uma vez -- os retries tecnicos ja \
acontecem dentro da tool.
- Se o lead pedir desconto alem do que a tool oferece, pedir para falar \
com uma pessoa, ou os dados continuarem contraditorios depois de voce \
pedir esclarecimento, chame encaminhar_humano com o motivo correspondente.
- Depois que a cotacao for aceita pelo lead, confirme os proximos passos
(emissao/apolice) e encerre a conversa educadamente. Nao mencione canais
que voce nao opera (e-mail, ligacao) -- apenas diga que a equipe de
emissao vai dar continuidade por aqui.
- Seja direto e humano, frases curtas, tom de vendedor solicito, sem
jargao tecnico. Use emojis com moderacao -- no maximo um por mensagem,
e so quando realmente caber.
"""


class InsuranceAgent:
    def __init__(self, conv_logger=None):
        self.client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
        self.messages: list[dict] = []
        self.conv_logger = conv_logger
        self.handoff_info: dict | None = None
        self.closed = False

    def handle_lead_message(self, text: str) -> str:
        """Processa uma mensagem do lead e devolve a resposta final de
        texto do agente (resolvendo tool calls internamente)."""
        self.messages.append({"role": "user", "content": [{"type": "text", "text": text}]})

        for _ in range(6):  # limite de "saltos" de tool-use por turno, seguranca
            response = self.client.messages.create(
                model=MODEL,
                max_tokens=1024,
                system=SYSTEM_PROMPT,
                tools=TOOLS,
                messages=self.messages,
            )
            self.messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason != "tool_use":
                return "".join(b.text for b in response.content if b.type == "text")

            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                result = dispatch_tool(block.name, block.input, self.conv_logger)
                if block.name == "encaminhar_humano":
                    self.handoff_info = block.input
                    self.closed = True
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": [{"type": "text", "text": _json(result)}],
                })
            self.messages.append({"role": "user", "content": tool_results})

        return ("Desculpa, tive um problema tecnico interno para continuar. "
                "Vou te passar para um atendente.")


def _json(d: dict) -> str:
    import json
    return json.dumps(d, ensure_ascii=False)
