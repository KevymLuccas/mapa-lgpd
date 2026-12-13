"""Relatórios do inventário: JSON, CSV e HTML (um arquivo autocontido).

Os relatórios só recebem o inventário agregado de :mod:`mapa_lgpd.varredura`,
que guarda amostras já mascaradas. Nenhum valor bruto chega aqui.
"""

from __future__ import annotations

import csv
import json
from html import escape
from pathlib import Path
from typing import Any, Iterable

AVISO_JURIDICO = (
    "Este relatório é um apoio técnico ao inventário de dados pessoais. Ele não é parecer "
    "jurídico e não substitui a análise do encarregado (DPO) ou de assessoria jurídica. "
    "Nomes e RG são detectados por heurística e podem ter falsos positivos e negativos."
)

FORMATOS = ("html", "json", "csv")

_ROTULO_RISCO = {"alto": "Alto", "medio": "Médio", "baixo": "Baixo", "nenhum": "Nenhum"}
_ROTULO_CONF = {"alta": "Alta", "media": "Média", "baixa": "Baixa"}
_ROTULO_CAT_SENSIVEL = {
    "saude": "saúde", "religiao": "religião", "filiacao_sindical": "filiação sindical",
    "origem_racial_etnica": "origem racial ou étnica", "biometria": "biometria",
    "genetico": "dado genético", "opiniao_politica": "opinião política", "vida_sexual": "vida sexual",
}


def proximos_passos(tipos: Iterable[str]) -> list[dict[str, str]]:
    """Recomendações genéricas, com artigos da Lei 13.709/2018 (LGPD)."""
    tipos = set(tipos)
    passos = [
        {
            "titulo": "Registre as operações de tratamento",
            "texto": "Use este inventário como ponto de partida do registro das operações de "
                     "tratamento: para cada fonte, anote finalidade, base legal, quem acessa, "
                     "por quanto tempo o dado fica guardado e com quem é compartilhado.",
            "artigos": "art. 37",
        },
        {
            "titulo": "Defina a base legal de cada tratamento",
            "texto": "Cada uso de dado pessoal precisa de uma das bases legais previstas na lei "
                     "(consentimento, obrigação legal, execução de contrato, legítimo interesse etc.).",
            "artigos": "art. 7º",
        },
        {
            "titulo": "Guarde só o necessário",
            "texto": "Revise colunas e arquivos que guardam dados sem uso claro. O princípio da "
                     "necessidade limita o tratamento ao mínimo para a finalidade. Elimine o que "
                     "não for mais necessário quando o tratamento terminar.",
            "artigos": "art. 6º, III; art. 16",
        },
        {
            "titulo": "Proteja as fontes de risco alto primeiro",
            "texto": "Restrinja o acesso, criptografe em repouso e em trânsito e registre quem "
                     "consulta as fontes marcadas como risco alto. Considere pseudonimizar ou "
                     "anonimizar cópias usadas em testes e análises.",
            "artigos": "art. 46",
        },
        {
            "titulo": "Prepare o atendimento aos titulares",
            "texto": "Saber onde cada dado está é o que permite responder a pedidos de acesso, "
                     "correção, eliminação e portabilidade dentro do prazo.",
            "artigos": "art. 18",
        },
        {
            "titulo": "Tenha um plano para incidentes",
            "texto": "Defina como detectar, conter e comunicar incidentes de segurança que possam "
                     "causar risco ou dano relevante aos titulares, incluindo a comunicação à ANPD.",
            "artigos": "art. 48",
        },
        {
            "titulo": "Indique o encarregado",
            "texto": "O encarregado pelo tratamento de dados pessoais (DPO) deve acompanhar este "
                     "inventário e ser o canal com titulares e com a ANPD.",
            "artigos": "art. 41",
        },
    ]
    if "DADO_SENSIVEL" in tipos:
        passos.insert(0, {
            "titulo": "Revise os possíveis dados sensíveis",
            "texto": "Foram encontrados indícios de dados pessoais sensíveis (saúde, religião, "
                     "origem racial ou étnica, filiação sindical, biometria etc.). Esses dados "
                     "têm hipóteses de tratamento mais restritas e pedem cuidado maior. Confirme "
                     "manualmente cada ocorrência: a detecção é por palavra-chave. Avalie a "
                     "necessidade de um relatório de impacto à proteção de dados pessoais.",
            "artigos": "art. 5º, II; art. 11; art. 38",
        })
    if "DATA_NASCIMENTO" in tipos:
        passos.append({
            "titulo": "Verifique dados de crianças e adolescentes",
            "texto": "Há datas de nascimento no inventário. Se houver titulares menores de idade, "
                     "o tratamento deve ser feito no melhor interesse deles, com as regras "
                     "específicas da lei.",
            "artigos": "art. 14",
        })
    passos.append({
        "titulo": "Dados anonimizados",
        "texto": "Dados anonimizados de forma irreversível, por meios técnicos razoáveis, deixam "
                 "de ser considerados dados pessoais. Pseudonimização (HMAC com chave) não é "
                 "anonimização: quem tem a chave consegue relacionar os registros.",
        "artigos": "art. 12",
    })
    return passos


# ------------------------------------------------------------------ JSON
def salvar_json(inventario: dict[str, Any], destino: Path) -> Path:
    destino.write_text(json.dumps(inventario, ensure_ascii=False, indent=2), encoding="utf-8")
    return destino


def carregar_json(origem: str | Path) -> dict[str, Any]:
    dados = json.loads(Path(origem).read_text(encoding="utf-8"))
    if not isinstance(dados, dict) or "fontes" not in dados:
        raise ValueError("o arquivo não parece um relatório JSON do mapa-lgpd")
    return dados


# ------------------------------------------------------------------- CSV
COLUNAS_CSV = [
    "fonte", "tipo_fonte", "risco_fonte", "local", "risco_local", "tipo", "rotulo", "categoria",
    "contagem", "confianca", "score_medio", "risco_tipo", "metodo", "amostras_mascaradas",
]


def linhas_csv(inventario: dict[str, Any]) -> Iterable[dict[str, Any]]:
    for f in inventario["fontes"]:
        for loc in f["locais"]:
            for a in loc["achados"]:
                yield {
                    "fonte": f["fonte"], "tipo_fonte": f["tipo_fonte"], "risco_fonte": f["risco"],
                    "local": loc["local"], "risco_local": loc["risco"], "tipo": a["tipo"],
                    "rotulo": a["rotulo"], "categoria": a["categoria"], "contagem": a["contagem"],
                    "confianca": a["confianca"], "score_medio": a["score_medio"],
                    "risco_tipo": a["risco"], "metodo": a["metodo"],
                    "amostras_mascaradas": " | ".join(a["amostras_mascaradas"]),
                }


def salvar_csv(inventario: dict[str, Any], destino: Path) -> Path:
    # utf-8-sig para o Excel abrir acentos corretamente; ";" é o separador do Excel pt-BR.
    with destino.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUNAS_CSV, delimiter=";")
        w.writeheader()
        for linha in linhas_csv(inventario):
            w.writerow(linha)
    return destino


# ------------------------------------------------------------------ HTML
_CSS = """
:root{--fundo:#f6f7f9;--cartao:#fff;--texto:#1d2330;--suave:#5b6475;--borda:#dde1e8;
--alto:#c0392b;--medio:#d68910;--baixo:#2e86c1;--ok:#1e8449;--destaque:#24364f}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,
Arial,sans-serif;background:var(--fundo);color:var(--texto)}
header{background:var(--destaque);color:#fff;padding:28px 40px}
header h1{margin:0 0 4px;font-size:26px}header p{margin:0;opacity:.85}
main{max-width:1180px;margin:0 auto;padding:24px 40px 60px}
h2{font-size:20px;margin:36px 0 12px;border-bottom:2px solid var(--borda);padding-bottom:6px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}
.card{background:var(--cartao);border:1px solid var(--borda);border-radius:8px;padding:14px 16px}
.card .n{font-size:28px;font-weight:700}.card .l{color:var(--suave);font-size:13px}
table{width:100%;border-collapse:collapse;background:var(--cartao);border:1px solid var(--borda);
border-radius:8px;overflow:hidden;margin-bottom:10px}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--borda);vertical-align:top}
th{background:#eef1f5;font-size:13px;color:var(--suave);font-weight:600}
tr:last-child td{border-bottom:none}td.num{text-align:right;font-variant-numeric:tabular-nums}
.selo{display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;font-weight:600;
color:#fff;white-space:nowrap}.r-alto{background:var(--alto)}.r-medio{background:var(--medio)}
.r-baixo{background:var(--baixo)}.r-nenhum{background:#7f8c8d}
.c-alta{background:var(--ok)}.c-media{background:var(--medio)}.c-baixa{background:#7f8c8d}
code{font-family:ui-monospace,Consolas,monospace;font-size:13px;background:#eef1f5;
padding:1px 5px;border-radius:4px}
details.fonte{background:var(--cartao);border:1px solid var(--borda);border-radius:8px;
margin-bottom:10px}details.fonte>summary{cursor:pointer;padding:12px 16px;font-weight:600;
display:flex;gap:10px;align-items:center;flex-wrap:wrap}details.fonte>div{padding:0 16px 12px}
.suave{color:var(--suave);font-weight:400;font-size:13px}
.aviso{background:#fff8e1;border:1px solid #f1d38a;border-radius:8px;padding:12px 16px}
.passos li{margin-bottom:10px}.passos .art{color:var(--suave);font-size:13px}
footer{color:var(--suave);font-size:13px;margin-top:40px}
"""


def _selo(classe: str, texto: str) -> str:
    return f'<span class="selo {escape(classe)}">{escape(texto)}</span>'


def _risco(r: str) -> str:
    return _selo(f"r-{r}", _ROTULO_RISCO.get(r, r))


def _conf(c: str) -> str:
    return _selo(f"c-{c}", _ROTULO_CONF.get(c, c))


def _amostras(a: dict[str, Any]) -> str:
    return " ".join(f"<code>{escape(s)}</code>" for s in a["amostras_mascaradas"])


def _subtipos(a: dict[str, Any]) -> str:
    if not a.get("subtipos"):
        return ""
    itens = []
    for s, n in sorted(a["subtipos"].items()):
        nome = _ROTULO_CAT_SENSIVEL.get(s, s) if a["tipo"] == "DADO_SENSIVEL" else s
        itens.append(f"{escape(str(nome))} ({n})")
    return f'<div class="suave">{", ".join(itens)}</div>'


def gerar_html(inv: dict[str, Any]) -> str:
    est = inv["estatisticas"]
    p: list[str] = []
    p.append("<!doctype html><html lang=\"pt-BR\"><head><meta charset=\"utf-8\">")
    p.append('<meta name="viewport" content="width=device-width,initial-scale=1">')
    p.append("<title>Inventário de dados pessoais (LGPD) - mapa-lgpd</title>")
    p.append(f"<style>{_CSS}</style></head><body>")
    p.append("<header><h1>Inventário de dados pessoais (LGPD)</h1>")
    alvos = ", ".join(inv.get("alvos", [])) or "-"
    p.append(f"<p>Gerado em {escape(inv.get('gerado_em', ''))} por mapa-lgpd "
             f"{escape(inv['ferramenta']['versao'])} &middot; alvos: {escape(alvos)} "
             f"&middot; limiar {escape(str(inv.get('limiar')))}</p></header><main>")

    p.append('<div class="cards">')
    for n, rotulo in [
        (est["fontes_varridas"], "fontes varridas"),
        (est["fontes_com_dados"], "fontes com dados pessoais"),
        (est["fontes_risco_alto"], "fontes de risco alto"),
        (est["locais_com_dados"], "colunas/locais com dados"),
        (est["total_ocorrencias"], "ocorrências"),
        (est["erros"], "erros de leitura"),
    ]:
        p.append(f'<div class="card"><div class="n">{n}</div><div class="l">{escape(rotulo)}</div></div>')
    p.append("</div>")

    p.append("<h2>Resumo por categoria</h2>")
    if not inv["resumo_por_categoria"]:
        p.append("<p>Nenhum dado pessoal encontrado com o limiar usado.</p>")
    else:
        p.append("<table><thead><tr><th>Categoria</th><th>Tipo de dado</th><th>Ocorrências</th>"
                 "<th>Fontes</th><th>Locais</th><th>Risco</th><th>Confiança máx.</th>"
                 "<th>Método</th></tr></thead><tbody>")
        for cat in inv["resumo_por_categoria"]:
            for i, t in enumerate(cat["tipos"]):
                celula_cat = (f'<td rowspan="{len(cat["tipos"])}"><strong>{escape(cat["categoria"])}'
                              f'</strong><div class="suave">{cat["ocorrencias"]} ocorrências</div></td>'
                              if i == 0 else "")
                p.append(f"<tr>{celula_cat}<td>{escape(t['rotulo'])}</td>"
                         f"<td class=\"num\">{t['ocorrencias']}</td><td class=\"num\">{t['fontes']}</td>"
                         f"<td class=\"num\">{t['locais']}</td><td>{_risco(t['risco'])}</td>"
                         f"<td>{_conf(t['confianca_maxima'])}</td>"
                         f"<td class=\"suave\">{escape(t['metodo'])}</td></tr>")
        p.append("</tbody></table>")

    p.append("<h2>Fontes</h2>")
    p.append('<p class="suave">Amostras sempre mascaradas: o relatório nunca guarda o valor original.</p>')
    for f in inv["fontes"]:
        aberto = " open" if f["risco"] == "alto" else ""
        p.append(f'<details class="fonte"{aberto}><summary>{_risco(f["risco"])} '
                 f'<span>{escape(f["fonte"])}</span><span class="suave">{escape(f["tipo_fonte"])} '
                 f'&middot; {f["ocorrencias"]} ocorrências &middot; {len(f["locais"])} '
                 f'{"local" if len(f["locais"]) == 1 else "locais"}</span>'
                 f"</summary><div><table><thead><tr><th>Local</th><th>Risco</th><th>Tipo</th>"
                 f"<th>Qtd.</th><th>Confiança</th><th>Amostras mascaradas</th></tr></thead><tbody>")
        for loc in f["locais"]:
            n = len(loc["achados"])
            for i, a in enumerate(loc["achados"]):
                pref = (f'<td rowspan="{n}">{escape(loc["local"])}</td><td rowspan="{n}">'
                        f'{_risco(loc["risco"])}</td>' if i == 0 else "")
                p.append(f"<tr>{pref}<td>{escape(a['rotulo'])}{_subtipos(a)}</td>"
                         f"<td class=\"num\">{a['contagem']}</td><td>{_conf(a['confianca'])}</td>"
                         f"<td>{_amostras(a)}</td></tr>")
        p.append("</tbody></table></div></details>")

    p.append("<h2>Próximos passos</h2><ol class=\"passos\">")
    for passo in inv.get("proximos_passos", []):
        p.append(f"<li><strong>{escape(passo['titulo'])}</strong> "
                 f"<span class=\"art\">(Lei 13.709/2018, {escape(passo['artigos'])})</span><br>"
                 f"{escape(passo['texto'])}</li>")
    p.append("</ol>")
    p.append(f'<div class="aviso"><strong>Aviso:</strong> {escape(AVISO_JURIDICO)}</div>')

    if inv.get("erros") or inv.get("avisos"):
        p.append("<h2>Erros e avisos da varredura</h2><ul>")
        for e in inv.get("erros", []):
            p.append(f"<li><code>{escape(e['fonte'])}</code>: {escape(e['erro'])}</li>")
        for a in inv.get("avisos", []):
            p.append(f"<li>{escape(a)}</li>")
        p.append("</ul>")

    p.append("<footer>Relatório gerado localmente pelo mapa-lgpd (licença MIT). "
             "Nenhum dado foi enviado para fora desta máquina.</footer></main></body></html>")
    return "\n".join(p)


def salvar_html(inventario: dict[str, Any], destino: Path) -> Path:
    destino.write_text(gerar_html(inventario), encoding="utf-8")
    return destino


_SALVADORES = {"html": salvar_html, "json": salvar_json, "csv": salvar_csv}


def gerar_relatorios(inventario: dict[str, Any], pasta: str | Path,
                     formatos: Iterable[str] = FORMATOS, nome: str = "inventario") -> list[Path]:
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    gerados = []
    for fmt in formatos:
        fmt = fmt.strip().lower()
        if fmt not in _SALVADORES:
            raise ValueError(f"formato desconhecido: {fmt} (use {', '.join(FORMATOS)})")
        gerados.append(_SALVADORES[fmt](inventario, pasta / f"{nome}.{fmt}"))
    return gerados
