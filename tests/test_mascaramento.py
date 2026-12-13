import json
from datetime import datetime

import pytest

from conftest import CARTAO, CNPJ, CPF, CPF_LIMPO, TITULO, UUID
from mapa_lgpd.mascaramento import (
    ChaveAusente,
    Mascarador,
    carregar_chave,
    generalizar_valor,
    mascarar_arquivo,
    mascarar_valor,
    normalizar_valor,
    pseudonimizar_valor,
)


# ---------------------------------------------------------------- valores
@pytest.mark.parametrize("tipo,valor,esperado", [
    ("CPF", CPF, "***.982.247-**"),
    ("CNPJ", CNPJ, "**.222.333/****-**"),
    ("CARTAO_CREDITO", CARTAO, "**** **** **** 1111"),
    ("TELEFONE", "(11) 98765-4321", "(11) *****-**21"),
    ("TELEFONE", "98765-4321", "*****-**21"),
    ("EMAIL", "maria.souza@exemplo.com.br", "m***@e***.com.br"),
    ("EMAIL", "ana@localhost", "a***@l***"),
    ("CEP", "01310-100", "013**-***"),
    ("PLACA", "ABC1D23", "*****23"),
    ("RG", "12.345.678-9", "**.345.***-*"),
    ("CHAVE_PIX", UUID, "3f2b****-****-****-****-********3d4e"),
    ("NOME", "Maria da Silva", "M**** da S****"),
    ("DATA_NASCIMENTO", "12/03/1985", "**/**/****"),
])
def test_mascarar_valor(tipo, valor, esperado):
    assert mascarar_valor(tipo, valor) == esperado


def test_mascarar_pix_derivado_usa_tipo_base():
    assert mascarar_valor("CHAVE_PIX", CPF, "CPF") == "***.982.247-**"


def test_normalizar_valor():
    assert normalizar_valor("CPF", CPF) == CPF_LIMPO
    assert normalizar_valor("TELEFONE", "+55 (11) 98765-4321") == "11987654321"
    assert normalizar_valor("TELEFONE", "123") == "123"
    assert normalizar_valor("EMAIL", " Ana@Exemplo.COM ") == "ana@exemplo.com"
    assert normalizar_valor("CHAVE_PIX", UUID.upper()) == UUID
    assert normalizar_valor("CHAVE_PIX", CPF) == CPF_LIMPO
    assert normalizar_valor("DATA_NASCIMENTO", "1/3/1985") == "1985-03-01"
    assert normalizar_valor("DATA_NASCIMENTO", "1985-03-01") == "1985-03-01"
    assert normalizar_valor("NOME", "  José   da Silva ") == "jose da silva"


def test_pseudonimizar_deterministico():
    chave = b"k" * 32
    a = pseudonimizar_valor("CPF", CPF, chave)
    assert a == pseudonimizar_valor("CPF", CPF_LIMPO, chave)
    assert a.startswith("CPF_") and len(a) == 4 + 16
    assert a != pseudonimizar_valor("CPF", CPF, b"x" * 32)
    assert CPF_LIMPO not in a


@pytest.mark.parametrize("tipo,valor,esperado", [
    ("CEP", "01310-100", "01xxx-xxx (SP)"),
    ("CEP", "00099-000", "00xxx-xxx (?)"),
    ("DATA_NASCIMENTO", "12/03/1985", "1985"),
    ("TELEFONE", "(11) 98765-4321", "DDD 11"),
    ("TELEFONE", "98765-4321", "[telefone]"),
    ("EMAIL", "ana@Exemplo.com", "*@exemplo.com"),
    ("CPF", CPF, "[CPF região fiscal ES, RJ]"),
    ("TITULO_ELEITOR", TITULO, "[título UF SP]"),
    ("CARTAO_CREDITO", CARTAO, "[cartão Visa]"),
    ("CARTAO_CREDITO", "9111 1111 1111 1111", "[cartão desconhecido]"),
    ("NOME", "Maria da Silva", "M. S."),
    ("CNPJ", CNPJ, "[CNPJ raiz 11222333]"),
    ("CHAVE_PIX", UUID, "[chave Pix]"),
    ("PLACA", "ABC1D23", "*****23"),
])
def test_generalizar(tipo, valor, esperado):
    assert generalizar_valor(tipo, valor) == esperado


# ------------------------------------------------------------------- chave
def test_chave_vem_do_ambiente(monkeypatch):
    monkeypatch.delenv("MAPA_LGPD_CHAVE", raising=False)
    with pytest.raises(ChaveAusente):
        carregar_chave()
    monkeypatch.setenv("MAPA_LGPD_CHAVE", "curta")
    with pytest.raises(ChaveAusente):
        carregar_chave()
    monkeypatch.setenv("OUTRA", "uma-chave-bem-comprida")
    assert carregar_chave("OUTRA") == b"uma-chave-bem-comprida"


def test_mascarador_validacoes():
    with pytest.raises(ValueError):
        Mascarador("apagar")
    with pytest.raises(ChaveAusente):
        Mascarador("pseudonimizar")
    with pytest.raises(ValueError):
        Mascarador(tipos=["XYZ"])


# ------------------------------------------------------------------ textos
TEXTO = f"Cliente Maria da Silva, CPF {CPF}, tel (11) 98765-4321, diagnóstico: diabetes"


def test_estrategias_em_texto():
    m = Mascarador("mascarar")
    saida = m.texto(TEXTO)
    assert CPF not in saida and "***.982.247-**" in saida and "(11) *****-**21" in saida
    assert "diabetes" in saida  # dado sensível só se pedido
    assert m.contagem["CPF"] == 1

    r = Mascarador("remover").texto(TEXTO)
    assert "[REMOVIDO:CPF]" in r and "[REMOVIDO:NOME]" in r

    g = Mascarador("generalizar").texto(TEXTO)
    assert "[CPF região fiscal ES, RJ]" in g and "DDD 11" in g and "M. S." in g

    s = Mascarador("remover", tipos=["DADO_SENSIVEL"]).texto(TEXTO)
    assert "[REMOVIDO:DADO_SENSIVEL]" in s and CPF in s


def test_pseudonimizar_texto_e_pix():
    m = Mascarador("pseudonimizar", chave=b"k" * 32)
    a = m.texto(f"CPF {CPF}")
    b = m.texto(f"pix {CPF_LIMPO}")
    # mesma pessoa, mesmo token, mesmo que um seja chave Pix sem máscara
    assert a.split()[-1] == b.split()[-1]


def test_valor_tipos_nao_texto():
    m = Mascarador()
    assert m.valor(None) is None and m.valor(True) is True
    assert m.valor(42) == 42
    assert m.valor(int(CPF_LIMPO), "cpf") == "***982247**"
    assert m.valor(datetime(1985, 3, 12), "data_nascimento") == "**/**/****"
    assert m.valor([1]) == [1]


# ---------------------------------------------------------------- arquivos
def test_mascarar_txt_e_sql(tmp_path):
    e = tmp_path / "a.txt"
    e.write_text(f"linha CPF {CPF}\r\nsem nada\n", encoding="utf-8")
    s = tmp_path / "saida" / "a.txt"
    c = mascarar_arquivo(e, s, Mascarador())
    assert c["CPF"] == 1
    conteudo = s.read_bytes().decode()
    assert CPF not in conteudo and "\r\n" in conteudo

    sql = tmp_path / "d.sql"
    sql.write_text(f"INSERT INTO t (cpf) VALUES ('{CPF}');\n", encoding="utf-8")
    mascarar_arquivo(sql, tmp_path / "d2.sql", Mascarador("remover"))
    assert "[REMOVIDO:CPF]" in (tmp_path / "d2.sql").read_text(encoding="utf-8")


def test_mascarar_csv(tmp_path):
    e = tmp_path / "c.csv"
    e.write_text(f"nome;cpf;obs\nMaria Souza;{CPF};ok\n", encoding="utf-8")
    mascarar_arquivo(e, tmp_path / "s.csv", Mascarador())
    linhas = (tmp_path / "s.csv").read_text(encoding="utf-8").splitlines()
    assert linhas[0] == "nome;cpf;obs"
    assert linhas[1].split(";")[1] == "***.982.247-**"
    assert linhas[1].split(";")[0] == "M**** S****"

    sem = tmp_path / "sem.csv"
    sem.write_text(f"{CPF},ana@exemplo.com\n{CPF},bia@exemplo.com,extra\n", encoding="utf-8")
    mascarar_arquivo(sem, tmp_path / "sem2.csv", Mascarador())
    texto = (tmp_path / "sem2.csv").read_text(encoding="utf-8")
    assert CPF not in texto and "ana@exemplo.com" not in texto

    vazio = tmp_path / "vazio.csv"
    vazio.write_text("", encoding="utf-8")
    assert not mascarar_arquivo(vazio, tmp_path / "vazio2.csv", Mascarador())


def test_mascarar_json_e_jsonl(tmp_path):
    e = tmp_path / "p.json"
    e.write_text(json.dumps({"pessoas": [{"nome": "Maria Souza", "cpf": CPF, "idade": 40, "ativo": True}]}),
                 encoding="utf-8")
    mascarar_arquivo(e, tmp_path / "s.json", Mascarador())
    d = json.loads((tmp_path / "s.json").read_text(encoding="utf-8"))
    p = d["pessoas"][0]
    assert p["cpf"] == "***.982.247-**" and p["idade"] == 40 and p["ativo"] is True

    j = tmp_path / "p.jsonl"
    j.write_text(f'{{"cpf": "{CPF}"}}\n\nlinha solta CPF {CPF}\n', encoding="utf-8")
    mascarar_arquivo(j, tmp_path / "s.jsonl", Mascarador())
    texto = (tmp_path / "s.jsonl").read_text(encoding="utf-8")
    assert CPF not in texto and texto.count("***.982.247-**") == 2


def test_mascarar_xlsx(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Nome", "CPF", "Nascimento", "Total"])
    ws.append(["Maria Souza", CPF, datetime(1985, 3, 12), 10])
    ws.append([None, int(CPF_LIMPO), None, "=D2*2"])
    wb.create_sheet("vazia")
    e = tmp_path / "f.xlsx"
    wb.save(e)
    mascarar_arquivo(e, tmp_path / "s.xlsx", Mascarador())
    ws2 = openpyxl.load_workbook(tmp_path / "s.xlsx").active
    assert ws2["B2"].value == "***.982.247-**"
    assert ws2["B3"].value == "***982247**"
    assert ws2["C2"].value == "**/**/****"
    assert ws2["D2"].value == 10 and ws2["D3"].value == "=D2*2"
    assert ws2["A1"].value == "Nome"


def test_mascarar_formato_nao_suportado_e_mesmo_arquivo(tmp_path):
    e = tmp_path / "a.txt"
    e.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError):
        mascarar_arquivo(e, e, Mascarador())
    b = tmp_path / "a.bin"
    b.write_bytes(b"\x00")
    with pytest.raises(ValueError):
        mascarar_arquivo(b, tmp_path / "b.bin", Mascarador())
