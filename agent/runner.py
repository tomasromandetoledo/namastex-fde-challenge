"""
Runner de linha de comando. Simula o canal WhatsApp: cada linha de entrada
(stdin interativo ou um arquivo de script) e uma mensagem do lead; a
resposta do agente e impressa e logada.

Uso:
    python -m agent.runner                     # modo interativo
    python -m agent.runner --script conversa.txt  # modo automatico (demo)
"""
from __future__ import annotations
import argparse
import sys
from .llm_agent import InsuranceAgent
from .logger import ConversationLogger


def run(script_lines: list[str] | None, log_path=None):
    conv_logger = ConversationLogger(path=log_path)
    agent = InsuranceAgent(conv_logger=conv_logger)
    print(f"[conversa {conv_logger.conversation_id} iniciada -- log em {conv_logger.path}]\n")

    def get_next_lead_message() -> str | None:
        if script_lines is not None:
            return script_lines.pop(0) if script_lines else None
        try:
            return input("lead> ")
        except EOFError:
            return None

    # abertura automatica do vendedor, igual ao padrao observado no dataset
    abertura = "Ola! Tudo bem? Sou da AutoSeguro, vi que voce tem interesse em um seguro de veiculo. Pode me contar um pouco sobre o carro?"
    print(f"agente> {abertura}\n")
    conv_logger.message_sent(abertura)

    while True:
        lead_msg = get_next_lead_message()
        if lead_msg is None or lead_msg.strip().lower() in ("sair", "exit", "quit"):
            break
        conv_logger.message_received("lead", lead_msg)

        reply = agent.handle_lead_message(lead_msg)
        print(f"agente> {reply}\n")
        conv_logger.message_sent(reply)

        if agent.closed:
            motivo = agent.handoff_info.get("motivo") if agent.handoff_info else "desconhecido"
            print(f"[conversa encaminhada para humano -- motivo: {motivo}]")
            conv_logger.conversation_closed(f"encaminhado:{motivo}")
            break
    else:
        conv_logger.conversation_closed("fim_sem_encaminhamento")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", help="arquivo texto com uma mensagem do lead por linha")
    ap.add_argument("--log", help="caminho do arquivo de log jsonl (default: logs/run.jsonl)")
    args = ap.parse_args()

    lines = None
    if args.script:
        with open(args.script, encoding="utf-8") as f:
            lines = [l.rstrip("\n") for l in f if l.strip()]

    from pathlib import Path
    log_path = Path(args.log) if args.log else None
    run(lines, log_path)


if __name__ == "__main__":
    main()
