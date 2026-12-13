import json
from datetime import date, datetime

import pytest

from conftest import CPF
from mapa_lgpd import leitores as L
from mapa_lgpd.leitores import (
    DependenciaAusente,
    detectar_codificacao,
    ler_csv,
    ler_docx,
    ler_json,
    ler_jsonl,
    ler_pdf,
    ler_sql,
    ler_texto,
    ler_xlsx,
    parece_cabecalho,
    tipo_arquivo,
)


def test_tipo_arquivo(tmp_path):
    assert tipo_arquivo("a.TXT") == "texto"
    assert tipo_arquivo("a.csv") == "csv"
    assert tipo_arquivo("a.exe") is None
    falso = tmp_path / "x.db"
    falso.write_bytes(b"nada")
    assert tipo_arquivo(falso) is None
    assert tipo_arquivo(tmp_path / "nao-existe.db") is None


def test_codificacoes(tmp_path):
    a = tmp_path / "a.txt"
    a.write_bytes("José".encode("utf-8"))
    assert detectar_codificacao(a) == "utf-8"
    a.write_bytes("﻿José".encode("utf-8"))
    assert detectar_codificacao(a) == "utf-8-sig"
    a.write_bytes("José Conceição".encode("cp1252"))
    assert detectar_codificacao(a) == "cp1252"
    assert [t.texto for t in ler_texto(a)] == ["José Conceição"]


def test_texto_linhas(tmp_path):
    a = tmp_path / "a.txt"
    a.write_text("um\n\n  \ntrês\r\n", encoding="utf-8")
    trechos = list(ler_texto(a))
    assert [(t.texto, t.posicao["linha"]) for t in trechos] == [("um", 1), ("três", 4)]


def test_linha_gigante_em_pedacos(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "BLOCO", 64)
    monkeypatch.setattr(L, "SOBREPOSICAO", 16)
    linha = "x" * 50 + f" CPF {CPF} " + "y" * 100
    a = tmp_path / "g.txt"
    a.write_text(linha + "\nfim\n", encoding="utf-8")
    trechos = list(ler_texto(a))
    assert trechos[-1].texto == "fim" and trechos[-1].posicao["linha"] == 2
    pedacos = [t for t in trechos if t.posicao["linha"] == 1]
    assert len(pedacos) > 1
    # reconstrói a linha a partir dos deslocamentos
    reconstruida = ""
    for t in pedacos:
        reconstruida = reconstruida[:t.posicao["deslocamento"]] + t.texto
    assert reconstruida == linha
    # o CPF é encontrado uma única vez (sobreposição não duplica)
    from mapa_lgpd.varredura import Varredor
    ocs = [o for o in Varredor().iterar_caminho(a) if o.achado.tipo == "CPF"]
    assert len(ocs) == 1


def test_linha_gigante_qualquer_posicao_conta_uma_vez(tmp_path, monkeypatch):
    from mapa_lgpd.varredura import Varredor
    monkeypatch.setattr(L, "BLOCO", 64)
    monkeypatch.setattr(L, "SOBREPOSICAO", 20)
    a = tmp_path / "g.txt"
    for prefixo in range(0, 200, 3):
        linha = "x" * prefixo + f" CPF {CPF} " + "y" * 150
        a.write_text(linha + "\n", encoding="utf-8")
        ocs = [o for o in Varredor().iterar_caminho(a) if o.achado.tipo == "CPF"]
        assert len(ocs) == 1, prefixo
        o = ocs[0]
        assert o.posicao["deslocamento"] + o.achado.inicio == prefixo + 5


def test_linha_gigante_sem_quebra_final(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "BLOCO", 32)
    monkeypatch.setattr(L, "SOBREPOSICAO", 8)
    a = tmp_path / "g.txt"
    a.write_text("a" * 64, encoding="utf-8")
    assert "".join(t.texto for t in ler_texto(a)).count("a") >= 64


def test_csv_com_cabecalho(tmp_path):
    a = tmp_path / "c.csv"
    a.write_text(f"nome;cpf;\nMaria;{CPF};x\n;;\n", encoding="utf-8")
    trechos = list(ler_csv(a))
    assert [(t.contexto, t.posicao["linha"]) for t in trechos] == [("nome", 2), ("cpf", 2), ("col3", 2)]
    assert trechos[1].local == "coluna cpf"


def test_csv_sem_cabecalho_e_vazio(tmp_path):
    a = tmp_path / "c.csv"
    a.write_text(f"{CPF},ana@exemplo.com\n{CPF},bia@exemplo.com,a mais\n", encoding="utf-8")
    trechos = list(ler_csv(a))
    assert trechos[0].posicao == {"linha": 1, "coluna": "col1"}
    assert trechos[-1].contexto == "col3"
    v = tmp_path / "v.csv"
    v.write_text("", encoding="utf-8")
    assert list(ler_csv(v)) == []


def test_parece_cabecalho():
    assert parece_cabecalho(["nome", "cpf"])
    assert not parece_cabecalho(["nome", 123])
    assert not parece_cabecalho(["ana@x.com"])
    assert not parece_cabecalho([None, ""])


def test_json(tmp_path):
    a = tmp_path / "a.json"
    a.write_text(json.dumps({"clientes": [{"cpf": CPF, "ativo": True, "n": 1.0, "x": None, "v": " "}]}),
                 encoding="utf-8")
    trechos = list(ler_json(a))
    assert [(t.posicao["caminho"], t.contexto, t.texto) for t in trechos] == [
        ("$.clientes[0].cpf", "cpf", CPF), ("$.clientes[0].n", "n", "1")]
    assert trechos[0].local == "chave $.clientes[].cpf"


def test_json_invalido_vira_jsonl(tmp_path):
    a = tmp_path / "a.json"
    a.write_text(f'{{"cpf": "{CPF}"}}\n{{"cpf": "{CPF}"}}\n', encoding="utf-8")
    trechos = list(ler_json(a))
    assert len(trechos) == 2 and trechos[1].posicao["linha"] == 2


def test_json_grande_lido_como_texto(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "LIMITE_JSON", 10)
    a = tmp_path / "a.json"
    a.write_text(json.dumps({"cpf": CPF}), encoding="utf-8")
    assert list(ler_json(a))[0].posicao["linha"] == 1


def test_jsonl_com_linha_quebrada(tmp_path):
    a = tmp_path / "a.jsonl"
    a.write_text(f'{{"a": "{CPF}"}}\n\nnão é json {CPF}\n', encoding="utf-8")
    trechos = list(ler_jsonl(a))
    assert trechos[0].posicao == {"caminho": "$.a", "linha": 1}
    assert trechos[1].local == "conteúdo" and trechos[1].posicao["linha"] == 3


def test_valor_texto():
    assert L._valor_texto(datetime(2000, 1, 2)) == "02/01/2000"
    assert L._valor_texto(datetime(2000, 1, 2, 10, 30)) == "2000-01-02 10:30:00"
    assert L._valor_texto(date(2000, 1, 2)) == "02/01/2000"
    assert L._valor_texto(2.5) == "2.5"
    assert L._valor_texto(False) is None


def test_xlsx(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Clientes"
    ws.append(["Nome", "CPF", None])
    ws.append(["Maria", CPF, "extra"])
    ws2 = wb.create_sheet("Sem cabecalho")
    ws2.append([CPF, 12345678909])
    wb.create_sheet("Vazia")
    a = tmp_path / "a.xlsx"
    wb.save(a)
    trechos = list(ler_xlsx(a))
    assert trechos[1].posicao == {"aba": "Clientes", "linha": 2, "coluna": "CPF"}
    assert trechos[2].contexto == "C"
    assert trechos[3].posicao == {"aba": "Sem cabecalho", "linha": 1, "coluna": "A"}
    assert trechos[4].texto == "12345678909"


def test_docx(tmp_path):
    docx = pytest.importorskip("docx")
    d = docx.Document()
    d.add_paragraph(f"CPF do cliente: {CPF}")
    d.add_paragraph("")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Nome", "CPF"
    t.cell(1, 0).text, t.cell(1, 1).text = "Maria Souza", CPF
    a = tmp_path / "a.docx"
    d.save(a)
    trechos = list(ler_docx(a))
    assert trechos[0].posicao == {"paragrafo": 1}
    assert trechos[-1].posicao == {"tabela": 1, "linha": 2, "coluna": "CPF"}


def _pdf_minimo(texto: str) -> bytes:
    """PDF de uma página com uma linha de texto (Helvetica)."""
    conteudo = f"BT /F1 12 Tf 72 720 Td ({texto}) Tj ET".encode("latin-1")
    objetos = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(conteudo)).encode() + b" >>\nstream\n" + conteudo + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    saida = b"%PDF-1.4\n"
    posicoes = []
    for i, obj in enumerate(objetos, start=1):
        posicoes.append(len(saida))
        saida += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(saida)
    saida += f"xref\n0 {len(objetos) + 1}\n0000000000 65535 f \n".encode()
    for p in posicoes:
        saida += f"{p:010d} 00000 n \n".encode()
    saida += f"trailer\n<< /Size {len(objetos) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return saida


def test_pdf(tmp_path):
    pytest.importorskip("pypdf")
    a = tmp_path / "a.pdf"
    a.write_bytes(_pdf_minimo(f"CPF {CPF}"))
    trechos = list(ler_pdf(a))
    assert trechos and CPF in trechos[0].texto and trechos[0].posicao == {"pagina": 1, "linha": 1}


def test_dependencia_ausente(tmp_path, monkeypatch):
    import builtins
    original = builtins.__import__

    def falso(nome, *a, **k):
        if nome in ("docx", "pypdf"):
            raise ImportError(nome)
        return original(nome, *a, **k)

    monkeypatch.setattr(builtins, "__import__", falso)
    with pytest.raises(DependenciaAusente):
        list(ler_docx(tmp_path / "x.docx"))
    with pytest.raises(DependenciaAusente):
        list(ler_pdf(tmp_path / "x.pdf"))


# -------------------------------------------------------------------- SQL
DUMP_MYSQL = f"""-- dump de teste
/*!40101 SET NAMES utf8 */;
CREATE TABLE IF NOT EXISTS `clientes` (
  `id` int NOT NULL,
  `nome` varchar(100) DEFAULT NULL,
  `cpf` char(14),
  `obs` text,
  PRIMARY KEY (`id`),
  KEY `idx` (`cpf`)
);
INSERT INTO `clientes` VALUES (1,'Ana D\\'Ávila','{CPF}','linha1\\nlinha2'),(2,'Bia O''Neil',NULL,'a;b');
INSERT INTO clientes (id, cpf) VALUES (3, '{CPF}');
INSERT INTO `clientes` VALUES (4,'Caio',CONCAT('x','y'),'');
UPDATE clientes SET obs = 'CPF {CPF}' WHERE id = 1;
DROP TABLE IF EXISTS lixo;
"""

DUMP_PG = f"""CREATE TABLE public.pessoas (
    id integer,
    "nome completo" text,
    cpf text
);
COPY public.pessoas (id, "nome completo", cpf) FROM stdin;
1\tMaria Souza\t{CPF}
2\t\\N\tcom\\ttab
\\.
INSERT INTO public.pessoas VALUES (3, E'Jo\\u00e3o', '{CPF}');
CREATE UNLOGGED TABLE t2 (a int);
COPY t2 FROM stdin;
9
\\.
SELECT 1
"""


def test_sql_mysql(tmp_path):
    a = tmp_path / "d.sql"
    a.write_text(DUMP_MYSQL, encoding="utf-8")
    trechos = list(ler_sql(a))
    porcol = [(t.posicao.get("tabela"), t.posicao.get("coluna"), t.posicao.get("registro"), t.texto)
              for t in trechos]
    assert ("clientes", "nome", 1, "Ana D'Ávila") in porcol
    assert ("clientes", "obs", 1, "linha1\nlinha2") in porcol
    assert ("clientes", "nome", 2, "Bia O'Neil") in porcol
    assert ("clientes", "obs", 2, "a;b") in porcol
    assert ("clientes", "cpf", 3, CPF) in porcol
    assert ("clientes", "id", 4, "4") in porcol
    outras = [t for t in trechos if t.local == "outras instruções"]
    assert len(outras) == 1 and CPF in outras[0].texto


def test_sql_postgres_copy(tmp_path):
    a = tmp_path / "d.sql"
    a.write_text(DUMP_PG, encoding="utf-8")
    trechos = list(ler_sql(a))
    porcol = [(t.posicao.get("tabela"), t.posicao.get("coluna"), t.posicao.get("registro"), t.texto)
              for t in trechos]
    assert ("pessoas", "nome completo", 1, "Maria Souza") in porcol
    assert ("pessoas", "cpf", 1, CPF) in porcol
    assert ("pessoas", "cpf", 2, "com\ttab") in porcol
    assert ("pessoas", "cpf", 3, CPF) in porcol
    assert ("t2", "a", 1, "9") in porcol
    assert all(t.texto != "\\N" for t in trechos)
