"""Validação cruzada com bibliotecas independentes e precisão no corpus sintético.

Exigem as dependências do extra ``teste`` (validate-docbr, brutils, python-stdnum).
"""

import sys
from pathlib import Path

import pytest

BENCH = Path(__file__).resolve().parent.parent / "benchmark"
sys.path.insert(0, str(BENCH))


def test_validacao_cruzada_sem_divergencia_nao_explicada():
    pytest.importorskip("validate_docbr")
    pytest.importorskip("brutils")
    pytest.importorskip("stdnum")
    import validacao_cruzada

    resumo = validacao_cruzada.rodar(1000, 7)
    for tipo, r in resumo.items():
        assert r["amostras"] >= 1000, tipo
        for lib, d in r["por_biblioteca"].items():
            assert d["nao_explicadas"] == 0, (tipo, lib, d["causas"])
    # concordância total onde não há diferença de regra conhecida
    for tipo, lib in [("CPF", "validate-docbr"), ("CPF", "brutils"), ("CNPJ", "validate-docbr"),
                      ("CNPJ", "brutils"), ("CNPJ", "stdnum"), ("PIS", "validate-docbr"),
                      ("CNH", "validate-docbr"), ("CNS", "validate-docbr"), ("LUHN", "stdnum")]:
        assert resumo[tipo]["por_biblioteca"][lib]["divergencias"] == 0, (tipo, lib)


def test_precisao_no_corpus_sintetico(tmp_path):
    import avaliar
    import gerar_corpus

    gerar_corpus.gerar(tmp_path, 60, 123)
    r = avaliar.avaliar(tmp_path)
    assert not r["erros_varredura"]
    for tipo, d in r["por_tipo"].items():
        if d["checksum"] and d["vp"] + d["fp"]:
            assert d["precisao"] >= 0.95, (tipo, d)
    assert r["total"]["precisao"] >= 0.95
    assert r["total"]["revocacao"] >= 0.85
