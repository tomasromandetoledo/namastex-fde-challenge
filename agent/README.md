# Agente AutoSeguro — FDE Challenge

Agente que atende um lead de seguro auto pelo WhatsApp (simulado via CLI),
qualifica, cota usando o `quote-service` e decide entre resolver sozinho ou
encaminhar pra um vendedor humano.

## Como rodar

```bash
# 1. Suba a API de cotação (na raiz do repo)
docker compose up --build
# ou: cd quote-service && uv run uvicorn app.main:app --port 8000

# 2. Instale as dependências do agente
pip install -r agent/requirements.txt

# 3. Configure sua chave da Anthropic
export ANTHROPIC_API_KEY=sk-ant-...
# (opcional) export AGENT_MODEL=claude-sonnet-5
# (opcional) export QUOTE_API_URL=http://localhost:8000

# 4a. Modo interativo (você digita como se fosse o lead)
python -m agent.runner

# 4b. Modo demo (roda um roteiro pronto, sem precisar digitar)
python -m agent.runner --script demo/conversa_caminho_feliz.txt
python -m agent.runner --script demo/conversa_recusa_idade.txt
python -m agent.runner --script demo/conversa_negociacao.txt
```

Cada execução grava um log estruturado em `logs/run.jsonl` (ou no caminho
passado via `--log`). Esse é o arquivo de rastreabilidade pedido no desafio.

## Testes

```bash
python tests/test_pii.py            # unitário, não precisa de nada no ar
python tests/test_quote_client.py    # precisa do quote-service rodando
```

## Arquitetura

```
lead (stdin/whatsapp) → runner.py → InsuranceAgent (llm_agent.py)
                                        │
                                        ├── tool: cotar_seguro ──→ quote_client.py ──→ quote-service (/quote)
                                        │        (retry + backoff, nunca expõe falha transiente ao LLM)
                                        │
                                        └── tool: encaminhar_humano (decisão final, sempre logada)
                                                        │
                                        ConversationLogger → logs/run.jsonl (PII mascarada)
```

Só duas tools. Isso foi proposital: menos superfície pro LLM "inventar"
caminho, mais fácil de auditar o que o agente pode ou não fazer.

## Decisões de engenharia (e por quê)

### 1. Sem framework de orquestração
O loop de tool-use é ~40 linhas sobre a API oficial da Anthropic
(`agent/llm_agent.py`). Dava pra usar LangChain/Agno/etc., mas pra um
agente com duas tools e uma política de decisão simples, isso só
adicionaria uma camada de abstração sem necessidade — mais difícil de
debugar, sem ganho real. Se o escopo crescesse (múltiplos agentes, memória
de longo prazo, mais integrações), aí sim valeria trocar.

### 2. Retry fica no código, não no LLM
A instabilidade do `/quote` (falhas 500/502/503 e respostas lentas) é
tratada inteiramente em `quote_client.py`: até 3 tentativas, timeout de 4s
por tentativa (menor que os 8s do modo lento do mock, então uma resposta
lenta já conta como falha transiente e é re-tentada), backoff exponencial
com jitter. **O Claude nunca vê uma falha transiente** — só vê o resultado
final (`ok`, `recusado`, `invalido` ou `indisponivel`). Isso evita que o
modelo "decida" tentar de novo por conta própria (lento, imprevisível,
difícil de testar) e principalmente evita que ele **invente um preço**
quando a API falha — a tool literalmente instrui "não invente, encaminhe".

Só 500/502/503/timeout são re-tentados. 422 (recusa de regra de negócio) e
400 (payload inválido) retornam na hora — repetir não muda o resultado,
é desperdício de tempo do lead.

### 3. Critério de handoff (explícito, em `agent/tools.py`)

| Motivo | Quando dispara | Por quê é do humano |
|---|---|---|
| `recusa_regra_negocio` | Idade ou veículo fora da faixa aceita (422 da API) | Só um humano pode avaliar exceção comercial |
| `indisponibilidade_infra` | `/quote` esgotou os retries | Nunca fechar sem preço confirmado |
| `solicitacao_explicita_humano` | Lead pede pra falar com pessoa | Respeito à preferência do lead |
| `negociacao_fora_de_escopo` | Desconto/condição que a tool não oferece | Agente não tem autonomia de preço além da tabela |
| `dados_inconsistentes` | Dados contraditórios mesmo após esclarecimento | Evita cotar com dado errado |

Cada handoff é logado com motivo estruturado + resumo — dá pra gerar
métrica de "por que estamos perdendo pro humano" sem parsing de texto.

### 4. PII: minimização antes de mascaramento
Reparei que o schema do `/quote` (`quote-service/app/main.py`) só pede
`plano_id`, `idade`, `veiculo_ano`, `cep` e `data_inicio` — **CPF, e-mail,
telefone e placa não são necessários pra cotar**. Então a primeira decisão
foi: o agente simplesmente **não pergunta** por esses dados (ver
`SYSTEM_PROMPT` em `llm_agent.py`). Isso resolve a maior parte do risco
antes mesmo de mascarar qualquer coisa.

Ainda assim, o dataset mostra que leads oferecem esses dados espontaneamente
("meu cpf é..., meu whats é..."). Pra isso existe `agent/pii.py`: mascara
CPF, e-mail, telefone e placa via regex antes de qualquer coisa ir pro log
— preservando idade, CEP e dados do veículo, que são necessários pra
auditoria e não identificam a pessoa sozinhos.

### 5. Rastreabilidade
`agent/logger.py` grava um evento JSONL por linha: `message_received`,
`message_sent`, `quote_attempt` (com tentativas, erros por tentativa, status
final) e `handoff_humano` (motivo + resumo). Cada evento tem
`conversation_id` e `event_id` únicos e timestamp. Formato plano de
propósito — dá pra inspecionar com `jq`/`pandas` sem infra extra; num
sistema real eu trocaria o sink por Postgres, mas manteria o mesmo formato
de evento.

## Uso do dataset (`dataset/conversations.parquet`)
Usei o dataset só pra calibrar o desenho do agente antes de codar — não
entra no runtime do agente:
- Confirmar que o desfecho `ganho` normalmente segue o roteiro
  qualificar → cotar → confirmar, o que validou o fluxo de tools escolhido.
- Ver como `veiculo_texto` aparece em texto livre ("e um Sandero 2022",
  sem padrão fixo) — por isso o agente extrai o ano via LLM em vez de regex.
- Ver os padrões de objeção (`OBJECOES` no gerador: preço, franquia,
  concorrente) — usei pra desenhar o critério `negociacao_fora_de_escopo`.
- Confirmar que PII aparece solta no meio do texto, sem padrão de campo —
  reforçou a necessidade de mascarar por regex em vez de assumir estrutura.

## Limitações conhecidas / próximos passos
- O agente não persiste estado entre reinícios do processo (histórico de
  mensagens vive em memória durante a execução). Pra produção real, mover
  `InsuranceAgent.messages` pra um store (Redis/Postgres) por
  `conversation_id`.
- Não há detecção de mídia (`image`/`audio`/`document`) — o dataset mostra
  que o lead às vezes manda CNH/foto/áudio; hoje o agente trataria a
  mensagem como texto vazio. Próximo passo natural: transcrever áudio e
  pedir confirmação por texto quando vier mídia.
- `MAX_ATTEMPTS=3` e `timeout=4s` foram escolhidos pra este mock
  específico (20% falha, 10% lento, 8s de lentidão); num serviço real eu
  calibraria com base em SLA real do sistema legado.
