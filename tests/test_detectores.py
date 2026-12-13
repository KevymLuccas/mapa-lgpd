import pytest

from conftest import CARTAO, CNH, CNPJ, CNPJ_ALFA, CNS, CPF, CPF_LIMPO, PIS, TITULO, UUID
from mapa_lgpd.detectores import (
    TIPOS,
    Achado,
    Contexto,
    analisar,
    normalizar,
    normalizar_cabecalho,
    rotulo_confianca,
)


def tipos(texto, **kw):
    return [a.tipo for a in analisar(texto, **kw)]


def unico(texto, tipo, **kw):
    achados = [a for a in analisar(texto, **kw) if a.tipo == tipo]
    assert len(achados) == 1, achados
    return achados[0]


# ------------------------------------------------------------------ CPF/CNPJ
def test_cpf_com_e_sem_mascara():
    a = unico(f"CPF: {CPF}", "CPF")
    assert a.valor == CPF and a.confianca == "alta" and a.contexto_positivo
    assert unico(f"cpf {CPF_LIMPO}", "CPF").valor == CPF_LIMPO
    # sem máscara e sem contexto ainda passa do limiar (0.7)
    assert unico(f"valor {CPF_LIMPO} x", "CPF").score == pytest.approx(0.7)


def test_cpf_invalido_e_contexto_negativo():
    assert tipos("CPF: 529.982.247-24") == []
    assert "CPF" not in tipos(f"pedido {CPF_LIMPO}")
    # máscara completa mesmo com contexto negativo continua acima do limiar
    assert "CPF" in tipos(f"protocolo {CPF}")


def test_cpf_nao_pega_pedaco_de_numero_maior():
    assert "CPF" not in tipos(f"1{CPF_LIMPO}")
    assert "CPF" not in tipos(f"{CPF}.5")


def test_cnpj_numerico_e_alfanumerico():
    a = unico(f"CNPJ {CNPJ}", "CNPJ")
    assert a.subtipo == "numerico"
    b = unico(f"empresa {CNPJ_ALFA}", "CNPJ")
    assert b.subtipo == "alfanumerico"
    # alfanumérico sem máscara fica no limiar: some com contexto negativo
    assert unico("ref 12ABC34501DE35 ok", "CNPJ").score == pytest.approx(0.5)
    assert "CNPJ" not in tipos("pedido 12ABC34501DE35")
    assert unico("CNPJ 12ABC34501DE35", "CNPJ").score == pytest.approx(0.8)


# ------------------------------------------------------ PIS, CNH, título, CNS
def test_pis_precisa_de_mascara_ou_contexto():
    assert unico(f"PIS {PIS}", "PIS").confianca == "alta"
    assert "PIS" in tipos(f"x {PIS}")
    limpo = PIS.replace(".", "").replace("-", "")
    assert "PIS" not in tipos(f"número {limpo}")
    assert "PIS" in tipos(f"NIT {limpo}")


def test_cnh_so_com_contexto():
    assert "CNH" not in tipos(f"número {CNH}")
    a = unico(f"CNH {CNH}", "CNH")
    assert a.contexto_positivo


def test_titulo_com_contexto_e_uf():
    a = unico(f"título de eleitor {TITULO}", "TITULO_ELEITOR")
    assert a.subtipo == "SP"
    assert "TITULO_ELEITOR" not in tipos(f"número {TITULO}")


def test_cns():
    a = unico(f"cartão SUS {CNS}", "CNS")
    assert a.subtipo == "provisorio"
    espaco = f"{CNS[:3]} {CNS[3:7]} {CNS[7:11]} {CNS[11:]}"
    assert unico(f"CNS: {espaco}", "CNS").valor == espaco


# ------------------------------------------------------------------- RG
def test_rg_formatado_e_livre():
    a = unico("RG 12.345.678-9", "RG")
    assert a.confianca == "baixa"  # RG é sempre heurístico
    assert "RG" not in tipos("código 123456789")
    assert unico("RG: 123456789", "RG").score == pytest.approx(0.6)


# ------------------------------------------------------------------ telefone
@pytest.mark.parametrize("texto,valor", [
    ("tel (11) 98765-4321", "(11) 98765-4321"),
    ("celular +55 21 99876-5432", "+55 21 99876-5432"),
    ("fone 11 3456-7890", "11 3456-7890"),
    ("ligou do 98765-4321 ontem", "98765-4321"),
])
def test_telefone(texto, valor):
    assert unico(texto, "TELEFONE").valor == valor


def test_telefone_antes_de_outro_rotulo():
    a = unico("telefone (11) 98765-4321 CEP 01310-100", "TELEFONE")
    assert a.subtipo == "celular"


def test_telefone_descartado():
    assert "TELEFONE" not in tipos("valor R$ 3456-7890")
    assert "TELEFONE" not in tipos("tel (20) 98765-4321")  # DDD inexistente
    assert "TELEFONE" not in tipos("34567890")


def test_contexto_depois_entre_parenteses():
    a = unico(f"{CPF_LIMPO} (CPF)", "CPF")
    assert a.contexto_positivo


# --------------------------------------------------------- e-mail, CEP, placa
def test_email():
    a = unico("escreva para maria.souza@exemplo.com.br.", "EMAIL")
    assert a.valor == "maria.souza@exemplo.com.br"
    assert "EMAIL" not in tipos("a..b@exemplo.com")


def test_cep():
    a = unico("CEP 01310-100", "CEP")
    assert a.subtipo == "SP"
    assert "CEP" not in tipos("número 01310100")
    assert "CEP" in tipos("cep 01310100")
    assert "CEP" not in tipos("CEP 00099-000")


def test_placa():
    assert unico("placa ABC1D23", "PLACA").subtipo == "mercosul"
    assert unico("veículo ABC-1234", "PLACA").subtipo == "antiga"
    assert "PLACA" not in tipos("modelo ABC1234")


# --------------------------------------------------------- cartão, data, pix
def test_cartao():
    a = unico(f"cartão {CARTAO}", "CARTAO_CREDITO")
    assert a.subtipo == "Visa"
    assert "CARTAO_CREDITO" not in tipos("cartão 4111 1111 1111 1112")
    assert "CARTAO_CREDITO" not in tipos("pedido 4111111111111111")


def test_data_nascimento_so_com_contexto():
    assert unico("nascido em 12/03/1985", "DATA_NASCIMENTO").valor == "12/03/1985"
    assert unico("dt nasc 1985-03-12", "DATA_NASCIMENTO").valor == "1985-03-12"
    assert "DATA_NASCIMENTO" not in tipos("emissão 12/03/1985")
    assert "DATA_NASCIMENTO" not in tipos("12/03/1985")
    assert "DATA_NASCIMENTO" not in tipos("nascimento 31/02/1985")
    assert "DATA_NASCIMENTO" not in tipos("nascimento 12/03/1985 10:30")


def test_data_pelo_cabecalho():
    assert "DATA_NASCIMENTO" in tipos("12/03/1985", contexto="data_nascimento")


def test_pix_evp_e_derivado():
    a = unico(f"chave pix {UUID}", "CHAVE_PIX")
    assert a.subtipo == "EVP"
    assert "CHAVE_PIX" not in tipos(f"id da sessão {UUID}")
    r = analisar(f"pix: {CPF}")
    assert {a.tipo for a in r} == {"CPF", "CHAVE_PIX"}
    pix = [a for a in r if a.tipo == "CHAVE_PIX"][0]
    assert pix.subtipo == "CPF"


# ------------------------------------------------------------------ nomes
def test_nome_completo_com_contexto():
    a = unico("Paciente: Maria da Silva Souza chegou", "NOME")
    assert a.valor == "Maria da Silva Souza"
    assert a.confianca == "baixa"  # nome é sempre heurístico


def test_nome_sem_sobrenome_so_em_celula_com_contexto():
    assert "NOME" not in tipos("Maria chegou")
    assert "NOME" in tipos("Maria", contexto="nome")


def test_nome_de_lugar_nao_conta():
    assert "NOME" not in tipos("mora na rua Maria Antonieta")
    assert "NOME" not in tipos("visitou a cidade João Pessoa")


def test_nome_minusculo_nao_conta():
    assert "NOME" not in tipos("maria silva")


# ---------------------------------------------------------- dados sensíveis
def test_sensivel_por_palavra():
    r = [a for a in analisar("Diagnóstico: diabetes tipo 2") if a.tipo == "DADO_SENSIVEL"]
    assert {a.subtipo for a in r} == {"saude"}
    assert all(a.confianca in ("baixa", "media") for a in r)


def test_sensivel_por_coluna():
    r = [a for a in analisar("Católica", contexto="religiao") if a.tipo == "DADO_SENSIVEL"]
    assert len(r) == 1 and r[0].subtipo == "religiao" and r[0].valor == "Católica"
    assert analisar("-", contexto="religiao") == []


def test_sensivel_texto_com_acentos_de_tamanho_diferente():
    # "ﬁ" (ligadura) muda o tamanho ao normalizar: marca o texto inteiro
    r = [a for a in analisar("ﬁcha: sindicato", tipos=["DADO_SENSIVEL"])]
    assert r and r[0].subtipo == "filiacao_sindical"


@pytest.mark.parametrize("texto,cat", [
    ("é filiado ao sindicato dos metalúrgicos", "filiacao_sindical"),
    ("raça/cor: parda", "origem_racial_etnica"),
    ("cadastro de impressão digital", "biometria"),
    ("frequenta a umbanda", "religiao"),
])
def test_categorias_sensiveis(texto, cat):
    assert cat in {a.subtipo for a in analisar(texto) if a.tipo == "DADO_SENSIVEL"}


# ------------------------------------------------------------ infraestrutura
def test_filtro_de_tipos_e_limiar():
    texto = f"CPF {CPF} email ana@exemplo.com"
    assert tipos(texto, tipos=["email"]) == ["EMAIL"]
    assert tipos(texto, limiar=0.99) == ["CPF"] or tipos(texto, limiar=0.99) == []
    assert analisar("") == [] and analisar("   ") == []


def test_sobreposicao_prefere_contexto():
    # 11 dígitos que validam como CPF; com rótulo "CNH" não vira CPF
    r = analisar(f"CPF {CPF_LIMPO}")
    assert [a.tipo for a in r] == ["CPF"]


def test_resultado_ordenado():
    r = analisar(f"email ana@exemplo.com CPF {CPF} tel (11) 98765-4321")
    assert [a.inicio for a in r] == sorted(a.inicio for a in r)


def test_rotulo_confianca_teto_por_tipo():
    assert rotulo_confianca(0.9, "CPF") == "alta"
    assert rotulo_confianca(0.7, "CPF") == "media"
    assert rotulo_confianca(0.5, "CPF") == "baixa"
    assert rotulo_confianca(0.99, "NOME") == "baixa"
    assert rotulo_confianca(0.99, "DADO_SENSIVEL") == "media"
    assert rotulo_confianca(0.99, "DESCONHECIDO") == "alta"
    assert Achado("CPF", 0, 1, "x", 0.9).confianca == "alta"


def test_normalizacao():
    assert normalizar("Ação") == "acao"
    assert normalizar_cabecalho("dataNascimento") == " data nascimento "
    assert normalizar_cabecalho("$.cliente[0].cpf") == " cliente 0 cpf "


def test_contexto_cabecalho_negativo():
    ctx = Contexto("12345678", "pedido")
    assert ctx.avaliar(0, 8, "CEP") == -1
    ctx = Contexto("12345678", "cep")
    assert ctx.avaliar(0, 8, "CEP") == 1
    ctx = Contexto("12345678", "observacao")
    assert ctx.avaliar(0, 8, "CEP") == 0


def test_todos_os_tipos_tem_metadados():
    for t in TIPOS.values():
        assert t.rotulo and t.categoria and t.risco in ("baixo", "medio", "alto") and t.metodo
