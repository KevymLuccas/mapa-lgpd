import csv
import json
import sqlite3

import pytest

from conftest import CARTAO, CPF, CPF_LIMPO
from mapa_lgpd.relatorio import (
    AVISO_JURIDICO,
    carregar_json,
    gerar_html,
    gerar_relatorios,
    proximos_passos,
)
from mapa_lgpd.varredura import Varredor, risco_conjunto, varrer

EMAIL = "maria.souza@exemplo.com.br"
TELEFONE = "(11) 98765-4321"


@pytest.fixture
def pasta(tmp_path):
    raiz = tmp_path / "dados"
    (raiz / "sub").mkdir(parents=True)
    (raiz / "clientes.csv").write_text(
        f"nome;cpf;email;telefone\nMaria Souza;{CPF};{EMAIL};{TELEFONE}\n", encoding="utf-8")
    (raiz / "sub" / "notas.txt").write_text(
        f"Paciente com diagnóstico de diabetes. Cartão {CARTAO}.\n", encoding="utf-8")
    (raiz / "sub" / "empresa.txt").write_text("CEP 01310-100\n", encoding="utf-8")
    (raiz / "ignorar.log").write_text(f"CPF {CPF}\n", encoding="utf-8")
    (raiz / "binario.exe").write_bytes(b"MZ")
    (raiz / "quebrado.json").write_text("{", encoding="utf-8")
    (raiz / "quebrado.xlsx").write_bytes(b"nao e xlsx")
    (raiz / "node_modules").mkdir()
    (raiz / "node_modules" / "x.txt").write_text(f"CPF {CPF}\n", encoding="utf-8")
    con = sqlite3.connect(raiz / "base.db")
    con.execute("CREATE TABLE t (cpf TEXT)")
    con.execute("INSERT INTO t VALUES (?)", (CPF_LIMPO,))
    con.commit()
    con.close()
    return raiz


def test_risco_conjunto():
    assert risco_conjunto([]) == "nenhum"
    assert risco_conjunto(["CEP", "PLACA"]) == "baixo"
    assert risco_conjunto(["EMAIL"]) == "medio"
    assert risco_conjunto(["CARTAO_CREDITO"]) == "alto"
    assert risco_conjunto(["DADO_SENSIVEL"]) == "alto"
    assert risco_conjunto(["CPF", "NOME"]) == "medio"
    assert risco_conjunto(["CPF", "NOME", "EMAIL"]) == "alto"


def test_varredura_pasta(pasta):
    progresso = []
    v = Varredor(ignorar=["*.log"], ao_varrer=progresso.append)
    inv = v.varrer([pasta])
    fontes = {f["fonte"]: f for f in inv["fontes"]}
    # caminhos relativos, com "/" e sem a pasta raiz
    assert set(fontes) == {"clientes.csv", "sub/notas.txt", "sub/empresa.txt", "base.db"}
    assert "node_modules/x.txt" not in progresso and "ignorar.log" not in progresso
    assert fontes["clientes.csv"]["risco"] == "alto"
    assert fontes["sub/notas.txt"]["risco"] == "alto"
    assert fontes["sub/empresa.txt"]["risco"] == "baixo"
    assert fontes["base.db"]["tipo_fonte"] == "sqlite"
    # risco alto vem primeiro
    assert [f["risco"] for f in inv["fontes"]] == sorted(
        [f["risco"] for f in inv["fontes"]], key=["alto", "medio", "baixo"].index)
    e = inv["estatisticas"]
    assert e["fontes_varridas"] == 6 and e["fontes_ignoradas"] == 2 and e["erros"] == 1
    assert e["fontes_risco_alto"] == 2
    assert inv["erros"][0]["fonte"] == "quebrado.xlsx"
    cats = {c["categoria"] for c in inv["resumo_por_categoria"]}
    assert {"Identificação", "Contato", "Financeiro"} <= cats or "Financeiro" in cats
    titulos = [p["titulo"] for p in inv["proximos_passos"]]
    assert len(titulos) == len(set(titulos))
    assert "art. 5º, II" in inv["proximos_passos"][0]["artigos"]


def test_varredura_arquivo_unico_e_inexistente(pasta, tmp_path):
    inv = varrer([pasta / "clientes.csv"], tipos=["cpf"])
    assert inv["fontes"][0]["fonte"] == "clientes.csv"
    assert inv["fontes"][0]["tipos"] == ["CPF"]
    with pytest.raises(FileNotFoundError):
        list(Varredor().iterar_caminho(tmp_path / "nao"))


def test_varredura_banco(pasta):
    url = "sqlite:///" + (pasta / "base.db").as_posix()
    inv = varrer(bancos=[url])
    assert inv["fontes"][0]["locais"][0]["local"] == "tabela t, coluna cpf"
    inv = varrer(bancos=["sqlite:///" + (pasta / "nao-existe.db").as_posix()])
    assert inv["estatisticas"]["erros"] == 1


def test_varredura_banco_sem_driver():
    inv = varrer(bancos=["postgresql://usuario:senha-secreta@localhost:1/db"])
    texto = json.dumps(inv)
    assert "senha-secreta" not in texto
    assert inv["avisos"] or inv["erros"]


def test_aviso_dependencia_ausente(pasta, monkeypatch):
    import builtins
    original = builtins.__import__

    def falso(nome, *a, **k):
        if nome == "docx":
            raise ImportError(nome)
        return original(nome, *a, **k)

    (pasta / "doc.docx").write_bytes(b"x")
    monkeypatch.setattr(builtins, "__import__", falso)
    inv = varrer([pasta / "doc.docx"])
    assert inv["avisos"] and "docx" in inv["avisos"][0]


def test_amostras_mascaradas_e_limitadas(tmp_path):
    a = tmp_path / "a.txt"
    a.write_text("\n".join(f"email{i}@exemplo.com" for i in range(10)), encoding="utf-8")
    inv = varrer([a])
    achado = inv["fontes"][0]["locais"][0]["achados"][0]
    assert achado["contagem"] == 10
    assert len(achado["amostras_mascaradas"]) <= 3
    assert all("***" in s for s in achado["amostras_mascaradas"])


def _valores_crus():
    return [CPF, CPF_LIMPO, EMAIL, TELEFONE, CARTAO, "Maria Souza", "98765-4321", "4111111111111111"]


def test_relatorios_nao_vazam_valores(pasta, tmp_path):
    inv = varrer([pasta])
    saida = tmp_path / "rel"
    gerados = gerar_relatorios(inv, saida)
    assert [g.name for g in gerados] == ["inventario.html", "inventario.json", "inventario.csv"]
    for g in gerados:
        conteudo = g.read_text(encoding="utf-8-sig")
        for valor in _valores_crus():
            assert valor not in conteudo, (g.name, valor)
    html = (saida / "inventario.html").read_text(encoding="utf-8")
    assert "<script" not in html and "http" not in html.replace("http-equiv", "")
    assert AVISO_JURIDICO.split(".")[0] in html
    linhas = list(csv.DictReader((saida / "inventario.csv").open(encoding="utf-8-sig"), delimiter=";"))
    assert any(r["tipo"] == "CPF" and r["amostras_mascaradas"] == "***.982.247-**" for r in linhas)


def test_relatorio_vazio_e_escape(tmp_path):
    inv = varrer([tmp_path])
    html = gerar_html(inv)
    assert "Nenhum dado pessoal encontrado" in html
    inv["erros"] = [{"fonte": "<b>x</b>", "erro": "<script>"}]
    inv["avisos"] = ["<i>a</i>"]
    html = gerar_html(inv)
    assert "<script>" not in html and "&lt;script&gt;" in html and "&lt;i&gt;" in html


def test_carregar_json(tmp_path, pasta):
    inv = varrer([pasta])
    gerar_relatorios(inv, tmp_path, ["json"])
    assert carregar_json(tmp_path / "inventario.json")["fontes"]
    (tmp_path / "x.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError):
        carregar_json(tmp_path / "x.json")
    with pytest.raises(ValueError):
        gerar_relatorios(inv, tmp_path, ["pdf"])


def test_proximos_passos():
    base = proximos_passos(set())
    com_sensivel = proximos_passos({"DADO_SENSIVEL"})
    com_nasc = proximos_passos({"DATA_NASCIMENTO"})
    assert len(com_sensivel) == len(base) + 1 and "art. 11" in com_sensivel[0]["artigos"]
    assert any("art. 14" in p["artigos"] for p in com_nasc)
    artigos = " ".join(p["artigos"] for p in com_sensivel + com_nasc)
    for art in ("art. 37", "art. 7º", "art. 46", "art. 18", "art. 48", "art. 41", "art. 12"):
        assert art in artigos
