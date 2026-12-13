"""Valores sintéticos válidos usados nos testes (gerados pelo próprio
algoritmo de dígito verificador, não pertencem a ninguém)."""

import pytest

from mapa_lgpd import validadores as v

CPF = "529.982.247-25"
CPF_LIMPO = "52998224725"
CNPJ = "11.222.333/0001-81"
CNPJ_ALFA = "12.ABC.345/01DE-35"
PIS = "120.34567.89-" + v.calcular_dv_pis("1203456789")
CNH = "123456789" + v.calcular_dv_cnh("123456789")
TITULO = "0043167201" + v.calcular_dv_titulo("0043167201")


def _cns_provisorio() -> str:
    corpo = "70000000000001"
    for ultimo in range(10):
        corpo = "7000000000000" + str(ultimo)
        soma = sum(int(c) * p for c, p in zip(corpo, range(15, 1, -1)))
        dv = (-soma) % 11
        if dv < 10:
            return corpo + str(dv)
    raise AssertionError  # pragma: no cover


CNS = _cns_provisorio()
CARTAO = "4111 1111 1111 1111"
UUID = "3f2b8c1e-4d5a-4b6c-8d7e-9f0a1b2c3d4e"


@pytest.fixture
def chave_env(monkeypatch):
    monkeypatch.setenv("MAPA_LGPD_CHAVE", "chave-de-teste-com-mais-de-16")
    return "MAPA_LGPD_CHAVE"
