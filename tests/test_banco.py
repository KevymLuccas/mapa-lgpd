import sqlite3

import pytest

from conftest import CPF
from mapa_lgpd.banco import caminho_sqlite, ler_banco, ler_sqlalchemy, ler_sqlite, ocultar_senha
from mapa_lgpd.leitores import DependenciaAusente


@pytest.fixture
def banco(tmp_path):
    caminho = tmp_path / "b.db"
    con = sqlite3.connect(caminho)
    con.execute('CREATE TABLE "clientes" (id INTEGER, nome TEXT, cpf TEXT, foto BLOB, nasc TEXT)')
    con.executemany("INSERT INTO clientes VALUES (?,?,?,?,?)", [
        (1, "Maria Souza", CPF, b"\x00\x01", "1985-03-12"),
        (2, None, CPF, None, None),
    ])
    con.execute("CREATE TABLE vazia (x TEXT)")
    con.commit()
    con.close()
    return caminho


def test_ocultar_senha():
    assert ocultar_senha("postgresql://u:segredo@host:5432/db") == "postgresql://u:***@host:5432/db"
    assert ocultar_senha("mysql+pymysql://u:p%40ss@h/db") == "mysql+pymysql://u:***@h/db"
    assert ocultar_senha("sqlite:///a.db") == "sqlite:///a.db"


def test_caminho_sqlite():
    assert caminho_sqlite("sqlite:///dados/a.db") == "dados/a.db"
    assert caminho_sqlite("sqlite:////C:/x/a.db") == "C:/x/a.db"
    assert caminho_sqlite("sqlite+pysqlite:///a%20b.db?mode=ro") == "a b.db"
    assert caminho_sqlite("postgresql://h/db") is None


def test_ler_sqlite(banco):
    trechos = list(ler_sqlite(banco))
    assert all(t.texto != "\x00\x01" for t in trechos)  # BLOB ignorado
    cpf = [t for t in trechos if t.contexto == "cpf"]
    assert [t.posicao["registro"] for t in cpf] == [1, 2]
    assert cpf[0].local == "tabela clientes, coluna cpf"
    assert len(list(ler_sqlite(banco, limite_linhas=1))) == 4  # id, nome, cpf, nasc


def test_sqlite_somente_leitura(banco):
    list(ler_sqlite(banco))
    con = sqlite3.connect(banco)
    assert con.execute("SELECT count(*) FROM clientes").fetchone()[0] == 2
    con.close()


def test_sqlite_inexistente(tmp_path):
    with pytest.raises(FileNotFoundError):
        list(ler_sqlite(tmp_path / "nao.db"))


def test_ler_banco_url(banco):
    url = "sqlite:///" + banco.as_posix()
    assert len(list(ler_banco(url))) == len(list(ler_sqlite(banco)))


def test_sqlalchemy_forcado(banco):
    pytest.importorskip("sqlalchemy")
    url = "sqlite:///" + banco.as_posix()
    via_sa = list(ler_banco(url, forcar_sqlalchemy=True))
    nativo = list(ler_sqlite(banco))
    assert sorted((t.contexto, t.texto) for t in via_sa) == sorted((t.contexto, t.texto) for t in nativo)
    assert len(list(ler_sqlalchemy(url, limite_linhas=1))) == 4


def test_sqlalchemy_ausente(monkeypatch):
    import builtins
    original = builtins.__import__

    def falso(nome, *a, **k):
        if nome == "sqlalchemy":
            raise ImportError(nome)
        return original(nome, *a, **k)

    monkeypatch.setattr(builtins, "__import__", falso)
    with pytest.raises(DependenciaAusente):
        list(ler_banco("postgresql://u:p@h/db"))
