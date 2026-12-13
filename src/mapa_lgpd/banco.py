"""Leitura de bancos de dados: SQLite nativo; PostgreSQL/MySQL via SQLAlchemy (extra)."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import unquote

from mapa_lgpd.leitores import DependenciaAusente, Trecho, _valor_texto

LOTE = 1000


def ocultar_senha(url: str) -> str:
    """Remove a senha de uma URL de conexão antes de exibir ou gravar."""
    return re.sub(r"(://[^:/@]+):[^@/]*@", r"\1:***@", url)


def caminho_sqlite(url: str) -> str | None:
    """``sqlite:///arquivo.db`` -> ``arquivo.db``; ``None`` se não for SQLite."""
    m = re.match(r"^sqlite(?:\+pysqlite)?:///(.*)$", url)
    if not m:
        return None
    caminho = unquote(m.group(1).split("?", 1)[0])
    if re.match(r"^/[A-Za-z]:[/\\]", caminho):  # sqlite:////C:/x.db
        caminho = caminho[1:]
    return caminho


def _celula(valor: Any) -> str | None:
    if isinstance(valor, (bytes, bytearray, memoryview)):
        return None
    return _valor_texto(valor)


def _q(nome: str) -> str:
    return '"' + nome.replace('"', '""') + '"'


def ler_sqlite(caminho: str | Path, limite_linhas: int | None = None) -> Iterator[Trecho]:
    """Lê todas as tabelas de um arquivo SQLite em modo somente leitura."""
    caminho = Path(caminho)
    if not caminho.is_file():
        raise FileNotFoundError(f"banco SQLite não encontrado: {caminho}")
    uri = caminho.resolve().as_uri() + "?mode=ro"
    conexao = sqlite3.connect(uri, uri=True)
    try:
        tabelas = [r[0] for r in conexao.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        for tabela in tabelas:
            colunas = [r[1] for r in conexao.execute(f"PRAGMA table_info({_q(tabela)})")]
            if not colunas:
                continue
            sql = f"SELECT {', '.join(_q(c) for c in colunas)} FROM {_q(tabela)}"
            if limite_linhas:
                sql += f" LIMIT {int(limite_linhas)}"
            cursor = conexao.execute(sql)
            registro = 0
            while True:
                lote = cursor.fetchmany(LOTE)
                if not lote:
                    break
                for linha in lote:
                    registro += 1
                    for coluna, valor in zip(colunas, linha):
                        texto = _celula(valor)
                        if texto is not None:
                            yield Trecho(texto, f"tabela {tabela}, coluna {coluna}", coluna,
                                         {"tabela": tabela, "coluna": coluna, "registro": registro})
    finally:
        conexao.close()


def ler_sqlalchemy(url: str, limite_linhas: int | None = None) -> Iterator[Trecho]:
    """Qualquer banco suportado pelo SQLAlchemy (PostgreSQL, MySQL, SQLite...)."""
    try:
        import sqlalchemy as sa
    except ImportError as e:
        raise DependenciaAusente(
            "bancos além do SQLite exigem o extra: pip install 'mapa-lgpd[bancos]'") from e
    motor = sa.create_engine(url)
    try:
        inspetor = sa.inspect(motor)
        metadados = sa.MetaData()
        for nome in sorted(inspetor.get_table_names()):
            tabela = sa.Table(nome, metadados, autoload_with=motor)
            consulta = sa.select(tabela)
            if limite_linhas:
                consulta = consulta.limit(int(limite_linhas))
            with motor.connect() as conexao:
                resultado = conexao.execution_options(stream_results=True).execute(consulta)
                for registro, linha in enumerate(resultado, start=1):
                    for coluna, valor in linha._mapping.items():
                        texto = _celula(valor)
                        if texto is not None:
                            yield Trecho(texto, f"tabela {nome}, coluna {coluna}", str(coluna),
                                         {"tabela": nome, "coluna": str(coluna), "registro": registro})
    finally:
        motor.dispose()


def ler_banco(url: str, limite_linhas: int | None = None, forcar_sqlalchemy: bool = False) -> Iterator[Trecho]:
    caminho = caminho_sqlite(url)
    if caminho is not None and not forcar_sqlalchemy:
        yield from ler_sqlite(caminho, limite_linhas)
    else:
        yield from ler_sqlalchemy(url, limite_linhas)
