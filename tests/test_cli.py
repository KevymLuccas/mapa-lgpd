import json
import subprocess
import sys

import pytest

from conftest import CPF
from mapa_lgpd.cli import main


@pytest.fixture
def dados(tmp_path):
    p = tmp_path / "dados"
    p.mkdir()
    (p / "c.csv").write_text(f"nome;cpf\nMaria Souza;{CPF}\n", encoding="utf-8")
    return p


def test_varrer_gera_relatorios(dados, tmp_path, capsys):
    saida = tmp_path / "rel"
    assert main(["varrer", str(dados), "--saida", str(saida)]) == 0
    out = capsys.readouterr()
    assert "1 fontes varridas" in out.out and "relatório:" in out.out
    assert "varrendo c.csv" in out.err
    inv = json.loads((saida / "inventario.json").read_text(encoding="utf-8"))
    assert inv["fontes"][0]["fonte"] == "c.csv"
    assert (saida / "inventario.html").exists() and (saida / "inventario.csv").exists()


def test_varrer_opcoes(dados, tmp_path, capsys):
    saida = dados / "relatorio"  # dentro do alvo: não pode ser varrida de novo
    args = ["varrer", str(dados), "--saida", str(saida), "--formatos", "json", "--tipos", "CPF",
            "--limiar", "0.9", "--ignorar", "*.txt", "-q"]
    assert main(args) == 0
    assert main(args) == 0
    inv = json.loads((saida / "inventario.json").read_text(encoding="utf-8"))
    assert [f["fonte"] for f in inv["fontes"]] == ["c.csv"]
    assert inv["limiar"] == 0.9
    assert "varrendo" not in capsys.readouterr().err


def test_varrer_banco_e_erros(dados, tmp_path, capsys):
    import sqlite3
    db = tmp_path / "b.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE t (cpf TEXT)")
    con.execute("INSERT INTO t VALUES (?)", (CPF,))
    con.commit()
    con.close()
    (dados / "ruim.xlsx").write_bytes(b"x")
    assert main(["varrer", str(dados), "--banco", "sqlite:///" + db.as_posix(),
                 "--saida", str(tmp_path / "r"), "--limite-linhas", "10"]) == 0
    err = capsys.readouterr().err
    assert "erro ao ler ruim.xlsx" in err


def test_varrer_aviso(tmp_path, capsys):
    assert main(["varrer", "--banco", "postgresql://u:segredo@localhost:1/db", "--saida", str(tmp_path / "r")]) == 0
    saida = capsys.readouterr()
    assert "segredo" not in saida.out + saida.err


def test_varrer_sem_alvo_ou_inexistente(tmp_path, capsys):
    assert main(["varrer"]) == 2
    assert main(["varrer", str(tmp_path / "nao-existe")]) == 2
    assert "não encontrado" in capsys.readouterr().err


@pytest.mark.parametrize("args", [
    ["varrer", ".", "--limiar", "2"],
    ["varrer", ".", "--tipos", "XPTO"],
    ["varrer", ".", "--formatos", "pdf"],
])
def test_argumentos_invalidos(args):
    with pytest.raises(SystemExit) as e:
        main(args)
    assert e.value.code == 2


def test_relatorio(dados, tmp_path, capsys):
    main(["varrer", str(dados), "--saida", str(tmp_path / "r"), "--formatos", "json", "-q"])
    assert main(["relatorio", str(tmp_path / "r" / "inventario.json"), "--saida", str(tmp_path / "r2")]) == 0
    assert (tmp_path / "r2" / "inventario.html").exists() and (tmp_path / "r2" / "inventario.csv").exists()
    (tmp_path / "x.json").write_text("{}", encoding="utf-8")
    assert main(["relatorio", str(tmp_path / "x.json")]) == 2
    assert main(["relatorio", str(tmp_path / "nao.json")]) == 2


def test_mascarar(dados, tmp_path, capsys, chave_env):
    s = tmp_path / "m.csv"
    assert main(["mascarar", str(dados / "c.csv"), "--saida", str(s)]) == 0
    assert CPF not in s.read_text(encoding="utf-8")
    assert "valores tratados" in capsys.readouterr().out

    assert main(["mascarar", str(dados / "c.csv"), "--saida", str(s), "--estrategia", "pseudonimizar"]) == 0
    assert "CPF_" in s.read_text(encoding="utf-8")

    vazio = tmp_path / "v.txt"
    vazio.write_text("nada aqui\n", encoding="utf-8")
    assert main(["mascarar", str(vazio), "--saida", str(tmp_path / "v2.txt")]) == 0
    assert "nada encontrado" in capsys.readouterr().out


def test_mascarar_erros(dados, tmp_path, monkeypatch):
    monkeypatch.delenv("MAPA_LGPD_CHAVE", raising=False)
    s = str(tmp_path / "m.csv")
    assert main(["mascarar", str(dados / "c.csv"), "--saida", s, "--estrategia", "pseudonimizar"]) == 2
    assert main(["mascarar", str(dados / "nao.csv"), "--saida", s]) == 2
    assert main(["mascarar", str(dados / "c.csv"), "--saida", str(dados / "c.csv")]) == 2


def test_tipos(capsys):
    assert main(["tipos"]) == 0
    out = capsys.readouterr().out
    assert "CPF" in out and "DADO_SENSIVEL" in out


def test_modulo_executavel(tmp_path):
    r = subprocess.run([sys.executable, "-m", "mapa_lgpd", "--versao"], capture_output=True, text=True)
    assert r.returncode == 0 and "mapa-lgpd" in r.stdout
