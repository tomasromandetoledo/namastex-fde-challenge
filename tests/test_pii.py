import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.pii import mask_pii


def test_masks_cpf():
    out = mask_pii("meu cpf é 389.083.863-43 e tenho 35 anos")
    assert "389.083.863-43" not in out
    assert "[CPF_REDACTED]" in out
    assert "35 anos" in out  # idade preservada


def test_masks_email():
    out = mask_pii("meu email é ursula.souza@gmail.com, obrigada")
    assert "ursula.souza@gmail.com" not in out
    assert "[EMAIL_REDACTED]" in out


def test_masks_telefone():
    out = mask_pii("o whats é esse mesmo +55 21 97224-2584")
    assert "97224-2584" not in out
    assert "[TELEFONE_REDACTED]" in out


def test_masks_placa():
    out = mask_pii("a placa é ABC1D23 se precisar")
    assert "ABC1D23" not in out
    assert "[PLACA_REDACTED]" in out


def test_preserves_non_pii():
    out = mask_pii("Toyota Corolla 2008, CEP 26703-384")
    assert "Toyota Corolla 2008" in out
    assert "26703-384" in out  # CEP preservado -- necessario pra cotar


if __name__ == "__main__":
    test_masks_cpf()
    test_masks_email()
    test_masks_telefone()
    test_masks_placa()
    test_preserves_non_pii()
    print("OK: todos os testes de pii.py passaram")
