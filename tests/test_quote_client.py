"""
Testes de integracao contra o quote-service rodando localmente
(http://localhost:8000). Exigem o servico no ar:
    docker compose up --build
ou
    cd quote-service && uv run uvicorn app.main:app --port 8000
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.quote_client import get_quote

BASE_URL = "http://localhost:8000"


def test_cotacao_normal_ok():
    r = get_quote(BASE_URL, {"plano_id": "completo", "idade": 35, "veiculo_ano": 2022,
                              "cep": "01310-100", "data_inicio": "2026-07-15"})
    assert r.status == "ok", r
    assert r.data["premio_mensal"] > 0
    assert "primeiro_pagamento_pro_rata" in r.data


def test_idade_acima_do_limite_recusa():
    # Nota: com a instabilidade simulada (20% falha / 10% lentidao por
    # tentativa), ha uma chance residual (~0.8% com 3 tentativas) de
    # esgotar os retries em "indisponivel" antes mesmo de chegar a regra
    # de negocio. Isso e esperado e e exatamente o caso que o handoff
    # 'indisponibilidade_infra' cobre -- entao aceitamos os dois status
    # aqui e so validamos o motivo quando a regra foi avaliada.
    r = get_quote(BASE_URL, {"plano_id": "essencial", "idade": 80, "veiculo_ano": 2020})
    assert r.status in ("recusado", "indisponivel"), r
    if r.status == "recusado":
        assert "75" in r.motivo


def test_veiculo_muito_velho_recusa():
    r = get_quote(BASE_URL, {"plano_id": "essencial", "idade": 30, "veiculo_ano": 1999})
    assert r.status in ("recusado", "indisponivel"), r


def test_plano_invalido():
    r = get_quote(BASE_URL, {"plano_id": "xpto", "idade": 30, "veiculo_ano": 2020})
    assert r.status in ("recusado", "invalido"), r


def test_retry_absorve_instabilidade():
    # Roda varias cotacoes validas -- com 20% de falha e 10% de lentidao
    # simuladas, o retry (3 tentativas, timeout 4s) deve conseguir "ok"
    # na esmagadora maioria das chamadas.
    sucesso = 0
    n = 15
    for _ in range(n):
        r = get_quote(BASE_URL, {"plano_id": "essencial", "idade": 40, "veiculo_ano": 2018})
        if r.status == "ok":
            sucesso += 1
    assert sucesso >= n - 2, f"muitas falhas mesmo com retry: {sucesso}/{n}"


if __name__ == "__main__":
    test_cotacao_normal_ok()
    test_idade_acima_do_limite_recusa()
    test_veiculo_muito_velho_recusa()
    test_plano_invalido()
    test_retry_absorve_instabilidade()
    print("OK: todos os testes de quote_client.py passaram")
