"""Leitores de arquivos: transformam cada formato em trechos de texto.

Um :class:`Trecho` é a menor unidade analisada (uma linha, uma célula, um
valor JSON). Os leitores trabalham em fluxo (linha a linha, linha de planilha
a linha de planilha) para não carregar arquivos grandes inteiros na memória.
"""

from __future__ import annotations

import codecs
import csv
import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path
from typing import Any, Iterator

#: Tamanho máximo de cada pedaço de linha (caracteres) antes de fatiar.
BLOCO = 1 << 20
#: Sobreposição entre pedaços de uma linha gigante (maior que qualquer dado).
SOBREPOSICAO = 256
#: Acima deste tamanho um .json é lido como texto, linha a linha.
LIMITE_JSON = 64 * 1024 * 1024


class DependenciaAusente(RuntimeError):
    """Formato exige um pacote opcional que não está instalado."""


@dataclass
class Trecho:
    texto: str
    local: str
    contexto: str = ""
    posicao: dict[str, Any] = field(default_factory=dict)
    #: achados que começam antes deste índice já foram contados no pedaço anterior
    ignorar_antes: int = 0
    #: achados que começam a partir deste índice serão contados no próximo pedaço
    ignorar_desde: int | None = None


EXTENSOES = {
    ".txt": "texto", ".log": "texto", ".md": "texto", ".xml": "texto", ".html": "texto",
    ".htm": "texto", ".yml": "texto", ".yaml": "texto", ".ini": "texto", ".cfg": "texto",
    ".csv": "csv", ".tsv": "csv",
    ".json": "json", ".jsonl": "jsonl", ".ndjson": "jsonl",
    ".xlsx": "xlsx", ".xlsm": "xlsx",
    ".docx": "docx",
    ".pdf": "pdf",
    ".sql": "sql",
    ".db": "sqlite", ".sqlite": "sqlite", ".sqlite3": "sqlite",
}


def tipo_arquivo(caminho: str | Path) -> str | None:
    tipo = EXTENSOES.get(Path(caminho).suffix.lower())
    if tipo == "sqlite":
        try:
            with open(caminho, "rb") as f:
                if f.read(16) != b"SQLite format 3\x00":
                    return None
        except OSError:
            return None
    return tipo


def detectar_codificacao(caminho: str | Path) -> str:
    """UTF-8 (com ou sem BOM) se os primeiros 256 KB decodificarem; senão cp1252."""
    with open(caminho, "rb") as f:
        amostra = f.read(256 * 1024)
    if amostra.startswith(codecs.BOM_UTF8):
        return "utf-8-sig"
    try:
        codecs.getincrementaldecoder("utf-8")().decode(amostra, final=False)
        return "utf-8"
    except UnicodeDecodeError:
        return "cp1252"


def abrir_texto(caminho: str | Path, newline: str | None = None):
    return open(caminho, encoding=detectar_codificacao(caminho), errors="replace", newline=newline)


# ------------------------------------------------------------------ texto
def _linhas_em_pedacos(f) -> Iterator[tuple[int, int, str, int, int | None]]:
    """(nº da linha, deslocamento, texto, ignorar_antes, ignorar_desde).

    Linhas maiores que ``BLOCO`` viram pedaços. Cada pedaço conta só os achados
    que começam antes do ``corte``; o pedaço seguinte repete ``SOBREPOSICAO``
    caracteres antes e depois do corte (contexto e dado inteiros) e conta só os
    achados que começam a partir dele. Assim nada é perdido nem contado duas vezes.
    """
    numero = 1
    deslocamento = 0
    sobra = ""
    ignorar_antes = 0
    while True:
        pedaco = f.readline(BLOCO)
        if not pedaco:
            if sobra:
                yield numero, deslocamento, sobra, ignorar_antes, None
            return
        completo = pedaco.endswith("\n") or len(pedaco) < BLOCO
        texto = sobra + pedaco.rstrip("\r\n")
        if completo:
            yield numero, deslocamento, texto, ignorar_antes, None
            numero += 1
            deslocamento = 0
            sobra = ""
            ignorar_antes = 0
        else:
            corte = max(ignorar_antes, len(texto) - SOBREPOSICAO)
            yield numero, deslocamento, texto, ignorar_antes, corte
            inicio = max(0, corte - SOBREPOSICAO)
            deslocamento += inicio
            sobra = texto[inicio:]
            ignorar_antes = corte - inicio


def ler_texto(caminho: str | Path, local: str = "conteúdo") -> Iterator[Trecho]:
    with abrir_texto(caminho, newline="") as f:
        for numero, desloc, texto, antes, desde in _linhas_em_pedacos(f):
            if texto.strip():
                yield Trecho(texto, local, "", {"linha": numero, "deslocamento": desloc}, antes, desde)


# -------------------------------------------------------------------- CSV
def _aumentar_limite_csv() -> None:
    limite = sys.maxsize
    while True:
        try:
            csv.field_size_limit(limite)
            return
        except OverflowError:
            limite //= 10


_PARECE_DADO = re.compile(r"\d{4,}|@")


def parece_cabecalho(celulas: list[Any]) -> bool:
    """Primeira linha é cabeçalho se nenhuma célula parece um dado (números longos, e-mail)."""
    textos = [str(c) for c in celulas if c is not None and str(c).strip()]
    if not textos:
        return False
    return not any(_PARECE_DADO.search(t) or isinstance(c, (int, float)) for t, c in zip(textos, celulas))


def detectar_dialeto(amostra: str):
    try:
        return csv.Sniffer().sniff(amostra, delimiters=",;\t|")
    except csv.Error:
        return csv.excel


def _nomes_colunas(primeira: list[Any], n: int) -> tuple[list[str], bool]:
    if parece_cabecalho(primeira):
        nomes = [str(c).strip() if c is not None and str(c).strip() else f"col{i + 1}" for i, c in enumerate(primeira)]
        return nomes + [f"col{i + 1}" for i in range(len(nomes), n)], True
    return [f"col{i + 1}" for i in range(n)], False


def ler_csv(caminho: str | Path) -> Iterator[Trecho]:
    _aumentar_limite_csv()
    with abrir_texto(caminho, newline="") as f:
        dialeto = detectar_dialeto(f.read(64 * 1024))
        f.seek(0)
        leitor = csv.reader(f, dialeto)
        primeira = next(leitor, None)
        if primeira is None:
            return
        nomes, tem_cabecalho = _nomes_colunas(primeira, len(primeira))
        linhas = leitor if tem_cabecalho else _encadear([primeira], leitor)
        numero = 2 if tem_cabecalho else 1
        for linha in linhas:
            for i, celula in enumerate(linha):
                if not celula.strip():
                    continue
                nome = nomes[i] if i < len(nomes) else f"col{i + 1}"
                yield Trecho(celula, f"coluna {nome}", nome, {"linha": numero, "coluna": nome})
            numero += 1


def _encadear(*iteraveis):
    for it in iteraveis:
        yield from it


# ------------------------------------------------------------------- JSON
def _valor_texto(valor: Any) -> str | None:
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, float) and valor.is_integer() and abs(valor) < 1e18:
        return str(int(valor))
    if isinstance(valor, datetime):
        if valor.time() == time(0, 0):
            return valor.strftime("%d/%m/%Y")
        return valor.isoformat(sep=" ")
    if isinstance(valor, date):
        return valor.strftime("%d/%m/%Y")
    texto = str(valor)
    return texto if texto.strip() else None


def percorrer_json(obj: Any, caminho: str = "$", chave: str = "") -> Iterator[tuple[str, str, str]]:
    """(caminho completo, chave mais próxima, texto) para cada valor escalar."""
    if isinstance(obj, dict):
        for k, val in obj.items():
            yield from percorrer_json(val, f"{caminho}.{k}", str(k))
    elif isinstance(obj, list):
        for i, val in enumerate(obj):
            yield from percorrer_json(val, f"{caminho}[{i}]", chave)
    else:
        texto = _valor_texto(obj)
        if texto is not None:
            yield caminho, chave, texto


_INDICE = re.compile(r"\[\d+\]")


def _trechos_json(obj: Any, extra: dict[str, Any] | None = None) -> Iterator[Trecho]:
    for caminho, chave, texto in percorrer_json(obj):
        posicao = {"caminho": caminho, **(extra or {})}
        yield Trecho(texto, f"chave {_INDICE.sub('[]', caminho)}", chave, posicao)


def ler_json(caminho: str | Path) -> Iterator[Trecho]:
    if os.path.getsize(caminho) > LIMITE_JSON:
        yield from ler_texto(caminho)
        return
    with abrir_texto(caminho) as f:
        conteudo = f.read()
    try:
        dados = json.loads(conteudo)
    except ValueError:
        yield from ler_jsonl(caminho)
        return
    yield from _trechos_json(dados)


def ler_jsonl(caminho: str | Path) -> Iterator[Trecho]:
    with abrir_texto(caminho, newline="") as f:
        for numero, desloc, texto, antes, desde in _linhas_em_pedacos(f):
            if not texto.strip():
                continue
            try:
                obj = json.loads(texto)
            except ValueError:
                yield Trecho(texto, "conteúdo", "", {"linha": numero, "deslocamento": desloc}, antes, desde)
                continue
            yield from _trechos_json(obj, {"linha": numero})


# ------------------------------------------------------------------- XLSX
def ler_xlsx(caminho: str | Path) -> Iterator[Trecho]:
    try:
        import openpyxl
        from openpyxl.utils import get_column_letter
    except ImportError as e:  # pragma: no cover - openpyxl é dependência obrigatória
        raise DependenciaAusente("leitura de .xlsx requer 'openpyxl'") from e
    wb = openpyxl.load_workbook(caminho, read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            linhas = ws.iter_rows(values_only=True)
            primeira = next(linhas, None)
            if primeira is None:
                continue
            primeira = list(primeira)
            if parece_cabecalho(primeira):
                nomes = [str(c).strip() if c is not None else get_column_letter(i + 1) for i, c in enumerate(primeira)]
                inicio = 2
            else:
                nomes = [get_column_letter(i + 1) for i in range(len(primeira))]
                linhas = _encadear([primeira], linhas)
                inicio = 1
            for numero, linha in enumerate(linhas, start=inicio):
                for i, valor in enumerate(linha):
                    texto = _valor_texto(valor)
                    if texto is None:
                        continue
                    nome = nomes[i] if i < len(nomes) else get_column_letter(i + 1)
                    yield Trecho(texto, f"aba {ws.title}, coluna {nome}", nome,
                                 {"aba": ws.title, "linha": numero, "coluna": nome})
    finally:
        wb.close()


# ------------------------------------------------------------------- DOCX
def ler_docx(caminho: str | Path) -> Iterator[Trecho]:
    try:
        import docx
    except ImportError as e:
        raise DependenciaAusente("leitura de .docx requer o extra: pip install 'mapa-lgpd[docx]'") from e
    documento = docx.Document(str(caminho))
    for i, par in enumerate(documento.paragraphs, start=1):
        if par.text.strip():
            yield Trecho(par.text, "texto", "", {"paragrafo": i})
    for t, tabela in enumerate(documento.tables, start=1):
        linhas = [[c.text for c in linha.cells] for linha in tabela.rows]
        if not linhas:
            continue
        nomes, tem_cab = _nomes_colunas(linhas[0], max(len(lin) for lin in linhas))
        for r, linha in enumerate(linhas[1:] if tem_cab else linhas, start=2 if tem_cab else 1):
            for i, celula in enumerate(linha):
                if celula.strip():
                    yield Trecho(celula, f"tabela {t}, coluna {nomes[i]}", nomes[i],
                                 {"tabela": t, "linha": r, "coluna": nomes[i]})


# -------------------------------------------------------------------- PDF
def ler_pdf(caminho: str | Path) -> Iterator[Trecho]:
    try:
        from pypdf import PdfReader
    except ImportError as e:
        raise DependenciaAusente("leitura de .pdf requer o extra: pip install 'mapa-lgpd[pdf]'") from e
    leitor = PdfReader(str(caminho))
    for p, pagina in enumerate(leitor.pages, start=1):
        texto = pagina.extract_text() or ""
        for n, linha in enumerate(texto.splitlines(), start=1):
            if linha.strip():
                yield Trecho(linha, "texto", "", {"pagina": p, "linha": n})


# -------------------------------------------------------------- SQL dump
_TOKEN_SQL = re.compile(
    r"""
     (?P<esp>\s+)
    |(?P<com>--[^\n]*|/\*.*?\*/)
    |(?P<str>[EeNn]?'(?:[^'\\]|\\.|'')*')
    |(?P<ident>"(?:[^"]|"")*"|`(?:[^`]|``)*`|\[[^\]]*\])
    |(?P<pal>[A-Za-z_][A-Za-z0-9_$]*)
    |(?P<num>[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)
    |(?P<pont>[(),;.])
    |(?P<outro>.)
    """,
    re.X | re.S,
)
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "", "\\": "\\", "'": "'", '"': '"'}


def _desescapar(s: str) -> str:
    if s[0] in "EeNn":
        s = s[1:]
    corpo = s[1:-1].replace("''", "'")
    return re.sub(r"\\(.)", lambda m: _ESCAPES.get(m.group(1), m.group(1)), corpo)


def _tokens(instrucao: str) -> list[tuple[str, str]]:
    toks = []
    for m in _TOKEN_SQL.finditer(instrucao):
        tipo = m.lastgroup
        if tipo in ("esp", "com"):
            continue
        toks.append((tipo, m.group()))
    return toks


def _nome_ident(tok: tuple[str, str]) -> str:
    tipo, valor = tok
    if tipo == "ident":
        return valor[1:-1]
    return valor


def _ler_nome_tabela(toks: list[tuple[str, str]], i: int) -> tuple[str, int]:
    partes = []
    while i < len(toks) and (toks[i][0] in ("pal", "ident") or toks[i][1] == "."):
        if toks[i][1] != ".":
            partes.append(_nome_ident(toks[i]))
        i += 1
        if partes and i < len(toks) and toks[i][0] in ("pal", "ident") and toks[i - 1][1] != ".":
            break
    return (partes[-1] if partes else "?"), i


def _ler_lista_nomes(toks, i) -> tuple[list[str], int]:
    nomes = []
    i += 1  # "("
    while i < len(toks) and toks[i][1] != ")":
        if toks[i][0] in ("pal", "ident"):
            nomes.append(_nome_ident(toks[i]))
        i += 1
    return nomes, i + 1


_RESTRICOES = {"PRIMARY", "KEY", "CONSTRAINT", "UNIQUE", "FOREIGN", "INDEX", "CHECK", "FULLTEXT", "SPATIAL", "EXCLUDE"}


def _colunas_create(toks) -> tuple[str, list[str]]:
    i = 2
    while i < len(toks) and toks[i][0] == "pal" and toks[i][1].upper() in ("IF", "NOT", "EXISTS", "TABLE"):
        i += 1
    tabela, i = _ler_nome_tabela(toks, i)
    colunas: list[str] = []
    if i >= len(toks) or toks[i][1] != "(":
        return tabela, colunas
    profundidade = 0
    esperando = True
    for tipo, valor in toks[i:]:
        if valor == "(":
            profundidade += 1
            if profundidade == 1:
                esperando = True
            continue
        if valor == ")":
            profundidade -= 1
            if profundidade == 0:
                break
            continue
        if profundidade == 1 and valor == ",":
            esperando = True
            continue
        if profundidade == 1 and esperando:
            esperando = False
            if tipo in ("pal", "ident") and not (tipo == "pal" and valor.upper() in _RESTRICOES):
                colunas.append(_nome_ident((tipo, valor)))
    return tabela, colunas


def _tabela_insert(toks) -> tuple[str, int]:
    i = 1
    while i < len(toks) and toks[i][1].upper() in ("INTO", "IGNORE", "LOW_PRIORITY", "DELAYED", "HIGH_PRIORITY"):
        i += 1
    return _ler_nome_tabela(toks, i)


def _valores_insert(toks, colunas_conhecidas: dict[str, list[str]]):
    """Gera (tabela, coluna, texto, nº da tupla) de um INSERT/REPLACE."""
    tabela, i = _tabela_insert(toks)
    colunas = colunas_conhecidas.get(tabela, [])
    if i < len(toks) and toks[i][1] == "(":
        colunas, i = _ler_lista_nomes(toks, i)
    while i < len(toks) and toks[i][1].upper() not in ("VALUES", "VALUE"):
        i += 1
    i += 1
    tupla = 0
    while i < len(toks):
        if toks[i][1] != "(":
            i += 1
            continue
        tupla += 1
        coluna = 0
        profundidade = 0
        i += 1
        while i < len(toks):
            tipo, valor = toks[i]
            if valor == "(":
                profundidade += 1
            elif valor == ")":
                if profundidade == 0:
                    break
                profundidade -= 1
            elif valor == "," and profundidade == 0:
                coluna += 1
            elif profundidade == 0 and tipo in ("str", "num"):
                texto = _desescapar(valor) if tipo == "str" else valor
                nome = colunas[coluna] if coluna < len(colunas) else f"col{coluna + 1}"
                if texto.strip():
                    yield tabela, nome, texto, tupla
            i += 1
        i += 1


def _instrucoes_sql(f) -> Iterator[tuple[int, str, str | None]]:
    """Divide o dump em instruções. Gera (linha, instrução, None) ou, em blocos
    ``COPY ... FROM stdin`` do PostgreSQL, (linha, linha de dados, "copy")."""
    buf: list[str] = []
    aspas: str | None = None
    comentario_bloco = False
    em_copy = False
    inicio_linha = 1
    for numero, linha in enumerate(f, start=1):
        if em_copy:
            conteudo = linha.rstrip("\r\n")
            if conteudo == "\\.":
                em_copy = False
                inicio_linha = numero + 1
                continue
            yield numero, conteudo, "copy"
            continue
        if not buf:
            inicio_linha = numero
        i = 0
        ini = 0
        n = len(linha)
        while i < n:
            c = linha[i]
            if comentario_bloco:
                if c == "*" and linha[i + 1:i + 2] == "/":
                    comentario_bloco = False
                    i += 1
            elif aspas:
                if c == "\\" and aspas == "'":
                    i += 1
                elif c == aspas:
                    if linha[i + 1:i + 2] == aspas:
                        i += 1
                    else:
                        aspas = None
            elif c in ("'", '"', "`"):
                aspas = c
            elif c == "-" and linha[i + 1:i + 2] == "-":
                break
            elif c == "/" and linha[i + 1:i + 2] == "*":
                comentario_bloco = True
                i += 1
            elif c == ";":
                buf.append(linha[ini:i])
                instrucao = "".join(buf).strip()
                buf = []
                ini = i + 1
                if instrucao:
                    yield inicio_linha, instrucao, None
                    if re.match(r"COPY\b.*\bFROM\s+stdin", instrucao, re.I | re.S):
                        em_copy = True
                        break
                inicio_linha = numero
            i += 1
        if not em_copy:
            buf.append(linha[ini:])
    resto = "".join(buf).strip()
    if resto:
        yield inicio_linha, resto, None


_COPY = re.compile(r"COPY\s+(?P<tab>[^\s(]+)\s*(?:\((?P<cols>[^)]*)\))?", re.I)
_COMENTARIO_INICIAL = re.compile(r"^(?:\s+|--[^\n]*|/\*.*?\*/)+", re.S)


def _desescapar_copy(campo: str) -> str | None:
    if campo == "\\N":
        return None
    return re.sub(r"\\(.)", lambda m: _ESCAPES.get(m.group(1), m.group(1)), campo)


def ler_sql(caminho: str | Path) -> Iterator[Trecho]:
    colunas_conhecidas: dict[str, list[str]] = {}
    tuplas: dict[str, int] = {}
    copy_tabela: str | None = None
    copy_colunas: list[str] = []
    with abrir_texto(caminho, newline="") as f:
        for numero, instrucao, modo in _instrucoes_sql(f):
            if modo == "copy":
                tuplas[copy_tabela] = tuplas.get(copy_tabela, 0) + 1
                for i, campo in enumerate(instrucao.split("\t")):
                    texto = _desescapar_copy(campo)
                    if texto is None or not texto.strip():
                        continue
                    nome = copy_colunas[i] if i < len(copy_colunas) else f"col{i + 1}"
                    yield Trecho(texto, f"tabela {copy_tabela}, coluna {nome}", nome,
                                 {"tabela": copy_tabela, "coluna": nome, "registro": tuplas[copy_tabela], "linha": numero})
                continue
            instrucao = _COMENTARIO_INICIAL.sub("", instrucao)
            primeira = instrucao.split(None, 1)[0].upper() if instrucao.split() else ""
            if primeira in ("INSERT", "REPLACE"):
                toks = _tokens(instrucao)
                tabela_ins = _tabela_insert(toks)[0]
                anteriores = tuplas.get(tabela_ins, 0)
                for tabela, coluna, texto, tupla in _valores_insert(toks, colunas_conhecidas):
                    yield Trecho(texto, f"tabela {tabela}, coluna {coluna}", coluna,
                                 {"tabela": tabela, "coluna": coluna, "registro": anteriores + tupla,
                                  "linha": numero})
                tuplas[tabela_ins] = anteriores + sum(_tuplas_contagem(toks))
            elif primeira == "CREATE" and re.match(r"CREATE\s+(?:TEMPORARY\s+|UNLOGGED\s+)?TABLE", instrucao, re.I):
                toks = _tokens(instrucao)
                if len(toks) > 2 and toks[1][1].upper() in ("TEMPORARY", "UNLOGGED"):
                    toks = toks[:1] + toks[2:]
                tabela, cols = _colunas_create(toks)
                colunas_conhecidas[tabela] = cols
            elif primeira == "COPY":
                m = _COPY.match(instrucao)
                copy_tabela = (m.group("tab").replace('"', "").split(".")[-1]) if m else "?"
                copy_colunas = [c.strip().strip('"') for c in m.group("cols").split(",")] if m and m.group("cols") else \
                    colunas_conhecidas.get(copy_tabela, [])
            elif primeira not in ("", "SET", "USE", "LOCK", "UNLOCK", "DROP", "ALTER", "BEGIN", "COMMIT",
                                  "START", "SELECT", "GRANT", "REVOKE", "COMMENT"):
                yield Trecho(instrucao, "outras instruções", "", {"linha": numero})


def _tuplas_contagem(toks):
    """Conta as tuplas de nível superior depois de VALUES."""
    i = 0
    while i < len(toks) and toks[i][1].upper() not in ("VALUES", "VALUE"):
        i += 1
    profundidade = 0
    for _, valor in toks[i + 1:]:
        if valor == "(":
            if profundidade == 0:
                yield 1
            profundidade += 1
        elif valor == ")":
            profundidade -= 1


LEITORES = {
    "texto": ler_texto,
    "csv": ler_csv,
    "json": ler_json,
    "jsonl": ler_jsonl,
    "xlsx": ler_xlsx,
    "docx": ler_docx,
    "pdf": ler_pdf,
    "sql": ler_sql,
}
