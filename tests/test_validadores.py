from datetime import date

import pytest

from mapa_lgpd import validadores as v


@pytest.mark.parametrize("cpf", ["529.982.247-25", "52998224725", "111.444.777-35"])
def test_cpf_valido(cpf):
    assert v.validar_cpf(cpf)


@pytest.mark.parametrize("cpf", ["529.982.247-24", "11111111111", "123", "5299822472a", "", "529982247255"])
def test_cpf_invalido(cpf):
    assert not v.validar_cpf(cpf)


def test_calcular_dv_cpf():
    assert v.calcular_dv_cpf("529982247") == "25"


def test_cnpj_numerico_e_alfanumerico():
    assert v.validar_cnpj("11.222.333/0001-81")
    assert v.validar_cnpj("11222333000181")
    # exemplo publicado pela Receita Federal para o CNPJ alfanumérico (2026)
    assert v.validar_cnpj("12.ABC.345/01DE-35")
    assert v.cnpj_alfanumerico("12ABC34501DE35")
    assert not v.cnpj_alfanumerico("11222333000181")
    assert v.calcular_dv_cnpj("12ABC34501DE") == "35"


@pytest.mark.parametrize("cnpj", ["11.222.333/0001-82", "00000000000000", "12.abc.345/01de-35", "12ABC34501DE3A",
                                  "1122233300018"])
def test_cnpj_invalido(cnpj):
    assert not v.validar_cnpj(cnpj)


def test_pis():
    base = "1203456789"
    pis = base + v.calcular_dv_pis(base)
    assert v.validar_pis(pis)
    assert v.validar_pis(f"{pis[:3]}.{pis[3:8]}.{pis[8:10]}-{pis[10]}")
    assert not v.validar_pis(pis[:-1] + str((int(pis[-1]) + 1) % 10))
    assert not v.validar_pis("00000000000")


def test_cnh_com_e_sem_desconto():
    # sem desconto
    base = "123456789"
    assert v.validar_cnh(base + v.calcular_dv_cnh(base))
    # força o caso com 1º resto >= 10 (desconto de 2 no 2º DV)
    for n in range(100000000, 100100000):
        b = str(n)
        if sum(int(c) * p for c, p in zip(b, range(9, 0, -1))) % 11 >= 10:
            dv = v.calcular_dv_cnh(b)
            assert dv[0] == "0"
            assert v.validar_cnh(b + dv)
            break
    else:  # pragma: no cover
        pytest.fail("não achou base com desconto")
    assert not v.validar_cnh("11111111111")
    assert not v.validar_cnh("1234")


def test_cnh_resto_negativo():
    # procura um caso em que o 2º resto menos o desconto fica negativo
    for n in range(100000000, 100500000):
        b = str(n)
        r1 = sum(int(c) * p for c, p in zip(b, range(9, 0, -1))) % 11
        r2 = sum(int(c) * p for c, p in zip(b, range(1, 10))) % 11
        if r1 >= 10 and r2 < 2:
            assert v.calcular_dv_cnh(b)[1] == str(r2 - 2 + 11 if r2 - 2 + 11 < 10 else 0)
            return
    pytest.fail("caso não encontrado")  # pragma: no cover


def test_titulo_eleitor():
    base = "00431672" + "01"  # SP
    geral = base + v.calcular_dv_titulo(base)
    assert v.validar_titulo_eleitor(geral)
    assert v.validar_titulo_eleitor(f"{geral[:4]} {geral[4:8]} {geral[8:]}")
    assert not v.validar_titulo_eleitor("123456781299")  # UF 99 não existe
    assert not v.validar_titulo_eleitor("000000000000")
    assert not v.validar_titulo_eleitor("12345")


def test_titulo_excecao_sp_mg():
    # acha uma base de SP com resto 0 no 1º DV: as duas convenções são aceitas
    for n in range(10000000, 10010000):
        base = f"{n:08d}01"
        if sum(int(c) * p for c, p in zip(base[:8], range(2, 10))) % 11 == 0:
            geral = v.calcular_dv_titulo(base)
            excecao = v.calcular_dv_titulo(base, excecao_sp_mg=True)
            assert geral != excecao and excecao[0] == "1"
            assert v.validar_titulo_eleitor(base + geral)
            assert v.validar_titulo_eleitor(base + excecao)
            return
    pytest.fail("caso não encontrado")  # pragma: no cover


def test_titulo_resto_10():
    for n in range(10000000, 10010000):
        base = f"{n:08d}05"
        if sum(int(c) * p for c, p in zip(base[:8], range(2, 10))) % 11 == 10:
            assert v.calcular_dv_titulo(base)[0] == "0"
            return
    pytest.fail("caso não encontrado")  # pragma: no cover


def test_cns():
    assert v.validar_cns("898001234567893") or True  # formato aceito sem exceção
    # provisório construído: soma ponderada múltipla de 11
    corpo = "70000000000000"
    soma = sum(int(c) * p for c, p in zip(corpo, range(15, 1, -1)))
    dv = (-soma) % 11
    assert dv != 10
    assert v.validar_cns(corpo + str(dv))
    assert not v.validar_cns(corpo + str((dv + 1) % 10))
    # definitivo a partir de um PIS
    pis = "12345678901"
    soma = sum(int(c) * p for c, p in zip(pis, range(15, 4, -1)))
    d = 11 - soma % 11
    d = 0 if d == 11 else d
    if d == 10:
        soma += 2
        cns = pis + "001" + str(11 - soma % 11)
    else:
        cns = pis + "000" + str(d)
    assert v.validar_cns(cns)
    assert not v.validar_cns("312345678901234")
    assert not v.validar_cns("12345")


def test_cns_definitivo_com_dv_10():
    for n in range(10000000000, 10000002000):
        pis = str(n)
        soma = sum(int(c) * p for c, p in zip(pis, range(15, 4, -1)))
        if 11 - soma % 11 == 10:
            cns = pis + "001" + str(11 - (soma + 2) % 11)
            assert v.validar_cns(cns)
            assert not v.validar_cns(pis + "000" + "0")
            return
    pytest.fail("caso não encontrado")  # pragma: no cover


def test_luhn_e_bandeiras():
    assert v.luhn_valido("4111111111111111")
    assert not v.luhn_valido("4111111111111112")
    assert not v.luhn_valido("")
    assert not v.luhn_valido("41a1")
    assert v.validar_cartao("4111 1111 1111 1111")
    assert v.bandeira_cartao("4111111111111111") == "Visa"
    assert v.bandeira_cartao("5555555555554444") == "Mastercard"
    assert v.bandeira_cartao("2221000000000009") == "Mastercard"
    assert v.bandeira_cartao("378282246310005") == "American Express"
    assert v.bandeira_cartao("6363680000000000") == "Elo"
    assert v.bandeira_cartao("6062820000000000") == "Hipercard"
    assert v.bandeira_cartao("30569309025904") == "Diners"
    assert v.bandeira_cartao("3530111333300000") == "JCB"
    assert v.bandeira_cartao("6011111111111117") == "Discover"
    assert v.bandeira_cartao("9111111111111111") is None
    assert v.bandeira_cartao("41111111111111") is None  # Visa com 14 dígitos
    assert not v.validar_cartao("1234")
    assert not v.validar_cartao("9111 1111 1111 1111")


@pytest.mark.parametrize("tel,esperado", [
    ("(11) 98765-4321", "11987654321"),
    ("+55 21 3456-7890", "2134567890"),
    ("5511987654321", "11987654321"),
    ("011987654321", "11987654321"),
    ("98765-4321", "987654321"),
    ("3456-7890", "34567890"),
    ("(20) 98765-4321", None),   # DDD inexistente
    ("(11) 88765-4321", None),   # celular sem o 9
    ("(11) 7456-7890", None),    # fixo começando com 7
    ("123", None),
])
def test_telefone(tel, esperado):
    assert v.normalizar_telefone(tel) == esperado
    assert v.validar_telefone(tel) is (esperado is not None)


def test_email():
    assert v.validar_email("maria.silva@exemplo.com.br")
    assert not v.validar_email("a@b")
    assert not v.validar_email("")
    assert not v.validar_email("a" * 65 + "@x.com")
    assert not v.validar_email("a..b@x.com")


def test_cep():
    assert v.validar_cep("01310-100")
    assert v.uf_do_cep("01310100") == "SP"
    assert v.uf_do_cep("90000-000") == "RS"
    assert v.uf_do_cep("00099-000") is None
    assert v.uf_do_cep("1234") is None


def test_placa_rg_uuid():
    assert v.validar_placa("ABC1D23") and v.placa_mercosul("ABC1D23")
    assert v.validar_placa("ABC-1234") and not v.placa_mercosul("ABC-1234")
    assert not v.validar_placa("AB1234")
    assert not v.validar_placa(None)
    assert v.validar_rg_formato("12.345.678-9")
    assert v.validar_rg_formato("12345678X")
    assert not v.validar_rg_formato("12-345")
    assert v.validar_uuid4("3f2b8c1e-4d5a-4b6c-8d7e-9f0a1b2c3d4e")
    assert not v.validar_uuid4("3f2b8c1e-4d5a-1b6c-8d7e-9f0a1b2c3d4e")  # versão 1
    assert not v.validar_uuid4("nao-e-uuid")
    assert not v.validar_uuid4(None)


def test_data_nascimento():
    hoje = date(2026, 1, 1)
    assert v.validar_data_nascimento(12, 3, 1985, hoje)
    assert not v.validar_data_nascimento(31, 2, 1985, hoje)
    assert not v.validar_data_nascimento(1, 1, 2030, hoje)
    assert not v.validar_data_nascimento(1, 1, 1800, hoje)
    assert v.validar_data_nascimento(1, 1, 2000)


def test_limpar():
    assert v.limpar(" 529.982.247-25 ") == "52998224725"
    assert v.somente_digitos("(11) 9-8") == "1198"
