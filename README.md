# mapa-lgpd

![python](https://img.shields.io/badge/python-3.10%2B-3776AB)
![licença](https://img.shields.io/badge/licen%C3%A7a-MIT-green)
![testes](https://img.shields.io/badge/testes-175%20passando-brightgreen)
![cobertura](https://img.shields.io/badge/cobertura-99%25-brightgreen)
![status](https://img.shields.io/badge/status-alpha-orange)

**Scanner e inventário de dados pessoais brasileiros para a LGPD.** O mapa-lgpd varre pastas, planilhas, dumps SQL e bancos de dados, encontra CPF, CNPJ (inclusive o alfanumérico de 2026), CNH, título de eleitor, PIS/PASEP/NIT, CNS, chave Pix, cartão, telefone, e-mail, CEP, placa, datas de nascimento, nomes e possíveis dados sensíveis, e gera um relatório HTML/JSON/CSV **por arquivo, tabela e coluna**. O relatório nunca traz o valor cru. Ele também gera cópias mascaradas ou pseudonimizadas dos arquivos.

<p align="center"><img src="docs/terminal.png" alt="mapa-lgpd rodando no terminal" width="90%"></p>

![Relatório HTML gerado sobre o corpus sintético](docs/relatorio-exemplo.png)

## O que resolve

A LGPD (Lei 13.709/2018) exige que o controlador saiba quais dados pessoais trata e onde eles estão. Sem isso não dá para manter o registro das operações (art. 37), elaborar o relatório de impacto (art. 38) nem atender o titular (art. 18). Na prática, o primeiro passo de um projeto de adequação é descobrir **onde** estão os CPFs, telefones e prontuários espalhados em planilhas, exportações e bancos legados.

As ferramentas abertas que existem hoje resolvem outro problema:

- **Presidio** (Microsoft) é um framework genérico de PII e não traz reconhecedores de CPF ou CNPJ.
- **tarja** (`tarja-presidio`, alpha) é um plugin do Presidio voltado a mascarar texto antes de enviá-lo a LLMs. É bom no que se propõe, mas não varre pastas nem bancos e não gera inventário.

O mapa-lgpd é um **scanner e gerador de inventário**. O mascaramento é um recurso secundário. Ele foi escrito do zero, sem código de nenhum dos dois projetos.

## Instalação

Requer Python 3.10 ou superior.

```bash
git clone https://github.com/KevymLuccas/mapa-lgpd.git mapa-lgpd
cd mapa-lgpd
python -m venv .venv
# Linux/macOS: source .venv/bin/activate    Windows: .venv\Scripts\activate
pip install -e .
```

Extras opcionais:

| Extra | Para quê |
|---|---|
| `pip install -e ".[bancos]"` | PostgreSQL/MySQL via SQLAlchemy (instale também o driver, ex.: `psycopg2-binary` ou `pymysql`) |
| `pip install -e ".[docx]"` | leitura de `.docx` (python-docx) |
| `pip install -e ".[pdf]"` | leitura de `.pdf` com texto (pypdf) |
| `pip install -e ".[todos]"` | todos os acima |
| `pip install -e ".[teste]"` | pytest, cobertura e as bibliotecas usadas na validação cruzada |

SQLite, CSV, JSON, TXT, XLSX e dumps SQL funcionam sem extras.

## Uso

### Varrer pastas e arquivos

```bash
mapa-lgpd varrer ./exportacoes ./planilhas --saida relatorio
mapa-lgpd varrer ./projeto --ignorar "*.log" --ignorar "backup/*"
mapa-lgpd varrer clientes.csv --tipos CPF,EMAIL,TELEFONE --limiar 0.7
```

As pastas são varridas de forma recursiva. `.git`, `node_modules`, ambientes virtuais e afins são ignorados. Arquivos grandes são lidos em fluxo, linha a linha, e linhas gigantes são lidas em blocos com sobreposição, então o arquivo nunca é carregado inteiro na memória.

Formatos: `.txt`, `.log`, `.md`, `.csv`, `.tsv`, `.json`, `.jsonl`, `.xlsx`, `.sql` (dumps MySQL com `INSERT` e PostgreSQL com `COPY`), `.docx` (extra) e `.pdf` (extra, só PDFs com camada de texto).

Saída de exemplo:

```text
  varrendo exemplo.txt
1 fontes varridas, 1 com dados pessoais (1 de risco alto), 6 ocorrências.
  Contato: E-mail: 1, Telefone: 1
  Identificação: CPF: 1
  Pessoal: Data de nascimento: 1, Nome de pessoa: 1
  Localização: CEP: 1
relatório: relatorio-mapa-lgpd/inventario.html
relatório: relatorio-mapa-lgpd/inventario.json
relatório: relatorio-mapa-lgpd/inventario.csv
```

### Varrer bancos

```bash
mapa-lgpd varrer --banco sqlite:///clientes.db
mapa-lgpd varrer --banco "postgresql://usuario@host/base" --limite-linhas 50000   # extra [bancos]
mapa-lgpd varrer --banco "mysql+pymysql://usuario@host/base"                     # extra [bancos]
```

O SQLite é aberto em modo somente leitura. Para bancos de servidor, prefira um usuário só de leitura e passe a senha pelo mecanismo do driver (ex.: `PGPASSWORD`). Se ela vier na URL, é ocultada em logs e relatórios.

### Relatório

`varrer` já gera `inventario.html` (arquivo único, sem dependências externas), `inventario.json` e `inventario.csv`. Para regenerar a partir do JSON:

```bash
mapa-lgpd relatorio relatorio-mapa-lgpd/inventario.json --saida outra-pasta --formatos html,csv
```

Para cada arquivo, tabela ou coluna, o relatório traz os tipos encontrados, a quantidade, a confiança (alta/média/baixa), **amostras mascaradas** e o risco (alto/médio/baixo). Traz também um resumo por categoria e uma seção de **próximos passos** com referências aos artigos da LGPD. Os caminhos são gravados relativos ao diretório atual.

### Mascarar e pseudonimizar

```bash
mapa-lgpd mascarar clientes.csv --saida clientes-mascarado.csv                       # padrão: mascarar
mapa-lgpd mascarar atendimentos.txt --saida anon.txt --estrategia remover
mapa-lgpd mascarar pacientes.json --saida pacientes-gen.json --estrategia generalizar

# pseudonimização determinística (HMAC-SHA256): a chave vem SEMPRE de variável de ambiente
export MAPA_LGPD_CHAVE="uma-chave-longa-e-secreta"        # PowerShell: $env:MAPA_LGPD_CHAVE = "..."
mapa-lgpd mascarar base.xlsx --saida base-pseudo.xlsx --estrategia pseudonimizar
```

Entrada: `Cliente Ana Souza, CPF 529.982.247-25, nascida em 12/03/1985, tel (11) 98765-4321, CEP 01310-100, e-mail ana.souza@exemplo.com.br`

| Estratégia | Saída |
|---|---|
| `mascarar` | `Cliente A** S****, CPF ***.982.247-**, nascida em **/**/****, tel (11) *****-**21, CEP 013**-***, e-mail a***@e***.com.br` |
| `pseudonimizar` | `Cliente NOME_40e222b9b2fd3b7e, CPF CPF_483d22db918b89f8, nascida em DATA_NASCIMENTO_b9e4…, tel TELEFONE_a0e0…, …` |
| `remover` | `Cliente [REMOVIDO:NOME], CPF [REMOVIDO:CPF], nascida em [REMOVIDO:DATA_NASCIMENTO], …` |
| `generalizar` | `Cliente A. S., CPF [CPF região fiscal ES, RJ], nascida em 1985, tel DDD 11, CEP 01xxx-xxx (SP), e-mail *@exemplo.com.br` |

A mesma chave sempre gera o mesmo pseudônimo, o que preserva joins entre arquivos. Sem a variável de ambiente, o comando falha: não existe chave padrão. Lembre que dado pseudonimizado **continua sendo dado pessoal** para a LGPD, que só deixa de fora os dados anonimizados (art. 12). Por padrão, `DADO_SENSIVEL` não é mascarado, porque é uma marcação por palavra-chave e não um valor. Use `--tipos` para controlar os tipos tratados.

Formatos de saída do `mascarar`: txt e similares, csv, json, jsonl, xlsx e sql.

Para ver os tipos detectados: `mapa-lgpd tipos`.

## Tipos suportados

| Tipo | Como valida | Confiança máx. | Risco |
|---|---|---|---|
| CPF | dígitos verificadores (mód. 11) + contexto; rejeita sequências repetidas | alta | médio |
| CNPJ | DV mód. 11, **inclui o alfanumérico** (IN RFB 2.229/2024, valor ASCII − 48) | alta | baixo |
| RG | só formato + contexto (não há DV nacional) | **baixa** | médio |
| CNH | DV do registro (algoritmo DENATRAN) + contexto | alta | médio |
| Título de eleitor | DV + código de UF (01–28) + contexto | alta | médio |
| PIS/PASEP/NIT | DV (pesos 3,2,9…2) + contexto | alta | médio |
| CNS (cartão SUS) | definitivo (1/2) e provisório (7/8/9), mód. 11 | alta | médio |
| Telefone | DDD do plano da Anatel + formato fixo/celular + contexto | alta | médio |
| E-mail | formato (RFC 5322 simplificada, sem pontos/hífens inválidos) | alta | médio |
| CEP | formato + faixa de CEP por UF + contexto | alta | baixo |
| Placa | padrão antigo (ABC-1234) e Mercosul (ABC1D23) + contexto | alta | baixo |
| Chave Pix | UUID v4 (EVP) e CPF/CNPJ/telefone/e-mail perto da palavra "pix" | alta | médio |
| Cartão de crédito | Luhn + prefixo de bandeira | alta | alto |
| Data de nascimento | data válida **com** contexto obrigatório ("nascimento", "dt_nasc"…) | alta | médio |
| Nome de pessoa | heurística: prenome de uma lista embutida (391 prenomes) + sobrenome capitalizado | **baixa** | médio |
| Possível dado sensível | palavras-chave do art. 5º, II (saúde, religião, filiação sindical, origem racial/étnica, biometria, genético, opinião política, vida sexual) | média | alto |

O contexto vem de palavras em pt-BR próximas ao valor ("CPF", "telefone", "nascimento", "pedido", "protocolo"…) ou do nome da coluna ou chave (`cpf_cliente`, `dt_nasc`). Palavras negativas reduzem o score. Um 11-dígitos válido como CPF ao lado de "protocolo" não é reportado. O limiar padrão é 0,5.

O risco do local é **alto** quando há cartão ou possível dado sensível, ou quando um identificador aparece junto com dois ou mais complementos (ex.: CPF + nome + telefone). É **médio** quando há algum tipo de risco médio e **baixo** nos demais casos.

## Acurácia medida

Todos os números abaixo são reais, gerados pelos scripts em [`benchmark/`](benchmark/) e reproduzíveis (veja [Reproduzir](#reproduzir)).

### Precisão e recall por detector

O corpus sintético tem 9 arquivos (CSV com e sem cabeçalho, XLSX, JSON, JSONL, TXT livre, SQLite e dump SQL), com **15.243 valores marcados** em posições conhecidas e **4.225 iscas**: números de pedido, protocolos, códigos de barras, CPFs com DV errado, datas que não são de nascimento, nomes de cidades etc. O corpus é gerado com semente fixa. Configuração padrão (limiar 0,5).

| Tipo | Gabarito | VP | FP | FN | Precisão | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| CPF | 1609 | 1609 | 3 | 0 | 0,998 | 1,000 | 0,999 |
| CNPJ | 407 | 407 | 0 | 0 | 1,000 | 1,000 | 1,000 |
| RG | 636 | 636 | 0 | 0 | 1,000 | 1,000 | 1,000 |
| CNH | 435 | 411 | 0 | 24 | 1,000 | 0,945 | 0,972 |
| Título de eleitor | 355 | 336 | 0 | 19 | 1,000 | 0,946 | 0,973 |
| PIS/PASEP/NIT | 367 | 336 | 0 | 31 | 1,000 | 0,916 | 0,956 |
| CNS | 337 | 337 | 0 | 0 | 1,000 | 1,000 | 1,000 |
| Telefone | 2305 | 2125 | 0 | 180 | 1,000 | 0,922 | 0,959 |
| E-mail | 1650 | 1650 | 0 | 0 | 1,000 | 1,000 | 1,000 |
| CEP | 1259 | 1259 | 0 | 0 | 1,000 | 1,000 | 1,000 |
| Placa | 434 | 429 | 0 | 5 | 1,000 | 0,988 | 0,994 |
| Chave Pix | 151 | 151 | 0 | 0 | 1,000 | 1,000 | 1,000 |
| Cartão de crédito | 132 | 132 | 3 | 0 | 0,978 | 1,000 | 0,989 |
| Data de nascimento | 1668 | 1343 | 0 | 325 | 1,000 | 0,805 | 0,892 |
| Nome de pessoa | 2654 | 2180 | 1 | 474 | 0,9995 | 0,821 | 0,902 |
| Possível dado sensível | 844 | 844 | 0 | 0 | 1,000 | 1,000 | 1,000 |
| **Total** | **15243** | **14185** | **7** | **1058** | **0,9995** | **0,931** | **0,964** |

Leitura honesta dos erros:

- **FP de CPF (3):** números de 11 dígitos sem rótulo que, por acaso, têm DV de CPF válido. Um deles é uma CNH, outro é um telefone num CSV sem cabeçalho. Sem contexto, não há como distinguir.
- **FP de cartão (3):** "referências" de 16 dígitos que passam no Luhn e têm prefixo de bandeira.
- **FP de nome (1):** "João Pessoa", a cidade.
- **FN:** CNH, PIS e título **sem nenhum contexto** (11–12 dígitos soltos são ambíguos demais para reportar sem rótulo), telefones sem DDD, placas antigas sem hífen e sem contexto, datas sem palavra de nascimento por perto, nomes em minúsculas ou com prenome fora da lista (440 dos 2.654 nomes do gabarito usam prenomes fora da lista embutida, de propósito).
- O RG tem 1,000 porque no corpus ele sempre aparece rotulado. Em dados reais sem rótulo, o RG **não** é detectado. Por isso a confiança dele é limitada a "baixa".

### Validação cruzada dos dígitos verificadores

`benchmark/validacao_cruzada.py` gera cerca de 3.000 documentos por tipo (metade válidos, gerados por nós e pelas próprias bibliotecas; metade inválidos, com dígito trocado, DV trocado ou números aleatórios; mais sequências repetidas) e compara o resultado do mapa-lgpd com o de [validate-docbr](https://pypi.org/project/validate-docbr/) 2.0.1, [brutils](https://pypi.org/project/brutils/) 2.5.0 e [python-stdnum](https://pypi.org/project/python-stdnum/) 2.2. Cada divergência é classificada por uma causa. O script falha se sobrar alguma divergência sem explicação.

| Tipo | Amostras | Biblioteca | Divergências | Causa |
|---|---:|---|---:|---|
| CPF | 3010 | validate-docbr / brutils | 0 / 0 | — |
| CPF | 3010 | stdnum | 9 | sequências repetidas (111.111.111-11): o mapa-lgpd rejeita de propósito, como a Receita |
| CNPJ (numérico e alfanumérico) | 3009 | validate-docbr / brutils / stdnum | 0 / 0 / 0 | — |
| PIS | 3010 | validate-docbr | 0 | — |
| PIS | 3010 | brutils | 1 | `00000000000`, rejeitado de propósito |
| CNH | 3010 | validate-docbr | 0 | — |
| CNH | 3010 | brutils | 155 | quando o 1º resto é ≥ 10, o algoritmo do DENATRAN aplica um desconto de 2 no 2º DV. No brutils esse desconto depende de `first_verificator > 9`, condição que nunca é verdadeira porque o DV já foi reduzido a 0. Nós concordamos com o validate-docbr |
| Título de eleitor | 3010 | validate-docbr | 63 | títulos de SP/MG com resto 0: o validate-docbr aceita só a regra geral (DV 0) |
| Título de eleitor | 3010 | brutils | 50 | mesmo caso: o brutils aceita só a exceção histórica de SP/MG (DV 1). O mapa-lgpd aceita as duas convenções |
| CNS | 3010 | validate-docbr | 0 | — |
| Cartão (Luhn) | 3010 | stdnum | 0 | — |
| Telefone | 3000 | brutils | 193 | 181 com DDD inexistente no plano da Anatel (o brutils aceita qualquer DDD de 11 a 99) e 12 na notação `0DD` (o mapa-lgpd remove o 0) |
| CEP | 3000 | brutils | 24 | CEPs `00xxx-xxx`, fora de qualquer faixa de UF |
| Placa | 3000 | brutils | 0 | — |
| E-mail | 3000 | brutils | 364 | 129 com rótulo de domínio começando/terminando em hífen (RFC 1035), 118 com parte local começando/terminando em ponto e 117 com pontos consecutivos (RFC 5322). O brutils aceita esses casos |

**Divergências sem explicação: 0.** Uma ressalva: os textos oficiais do TSE (título) e do DENATRAN/SENATRAN (CNH) não puderam ser consultados diretamente durante o desenvolvimento, porque os sites recusaram o acesso automatizado. As regras foram conferidas contra as implementações de referência acima e contra a documentação pública dos algoritmos. No caso do título de SP/MG com resto 0, as fontes divergem entre si, e por isso o mapa-lgpd aceita as duas formas. O CNPJ alfanumérico segue o exemplo oficial da Receita (`12.ABC.345/01DE-35`, válido).

### Comparação com o tarja

`benchmark/comparar_tarja.py` roda o tarja 0.12.0 (`tarja.find`, configuração padrão) e o mapa-lgpd (limiar padrão) linha a linha nos dois arquivos de texto livre do corpus, só nos tipos que os dois cobrem.

| Tipo | Itens | mapa-lgpd P | mapa-lgpd R | tarja P | tarja R |
|---|---:|---:|---:|---:|---:|
| CPF | 67 | 0,971 | 1,000 | 0,971 | 1,000 |
| CNPJ | 32 | 1,000 | 1,000 | 1,000 | 1,000 |
| CNS | 37 | 1,000 | 1,000 | 1,000 | 1,000 |
| PIS/NIT | 67 | 1,000 | 0,537 | 0,882 | 1,000 |
| Título de eleitor | 55 | 1,000 | 0,655 | 1,000 | 1,000 |
| CNH | 55 | 1,000 | 0,564 | 1,000 | 0,564 |
| Placa | 54 | 1,000 | 0,907 | 0,818 | 1,000 |
| Pix (EVP) | 9 | 1,000 | 1,000 | 1,000 | 1,000 |
| Telefone | 177 | 1,000 | 0,898 | 0,910 | 0,684 |
| CEP | 59 | 1,000 | 1,000 | 1,000 | 1,000 |
| Cartão | 41 | 0,932 | 1,000 | 0,932 | 1,000 |

Resumo: os dois empatam nos tipos com DV forte. O tarja tem mais recall em PIS e título sem contexto, ao custo de falsos positivos em PIS e placa. O mapa-lgpd prioriza precisão, que é o que importa num inventário que alguém vai auditar. **Ressalvas:** o corpus foi escrito pelo mesmo autor do mapa-lgpd, então leia esta tabela como indicativa, não como benchmark independente. Além disso, o tarja foi feito para outro uso (mascarar texto para LLMs) e não tem detectores de e-mail, nome ou dado sensível, nem varre arquivos ou bancos.

### Prova de que o relatório não vaza valores

`benchmark/verificar_vazamento.py` procura cada um dos 14.559 valores do gabarito nos arquivos `inventario.html/.json/.csv`, tanto na forma original quanto só com os dígitos e letras. Resultado na última execução: **nenhum valor cru encontrado**.

## Limitações

- **Não é consultoria jurídica.** O relatório ajuda a montar o inventário, mas não substitui a análise de base legal, finalidade e necessidade, que cabe ao controlador e ao encarregado (DPO). Os artigos citados nos próximos passos são referências gerais.
- **Nomes e RG são heurísticos** e saem com confiança "baixa". Nomes com prenome fora da lista, em minúsculas ou sozinhos escapam, e nomes de lugares como "João Pessoa" podem virar falso positivo. RG sem rótulo não é detectado.
- **"Possível dado sensível" é marcação por palavra-chave.** Indica que vale olhar o local, mas não prova que há dado sensível de uma pessoa identificável.
- **Documentos sem contexto:** CNH, PIS e título soltos, sem rótulo nem nome de coluna, muitas vezes não são reportados. A escolha é deliberada, para não encher o relatório de falsos positivos. Use `--limiar` mais baixo se preferir recall.
- **As amostras mascaradas mostram parte dos dígitos** (ex.: `***.982.247-**`), para que o operador reconheça o padrão. O relatório continua sendo um documento interno e deve ser tratado como tal.
- **PostgreSQL e MySQL** passam pelo SQLAlchemy. O caminho do SQLAlchemy foi testado sobre SQLite, mas **não** contra servidores PostgreSQL ou MySQL reais.
- **PDFs escaneados ou imagens** não são lidos (não há OCR). `.doc`, `.xls` e `.ods` não são suportados.
- **A acurácia foi medida em corpus sintético** feito pelo próprio autor. Dados reais têm formatos que o corpus não prevê. Contribuições com casos reais (anonimizados!) que falham são muito bem-vindas.

## Reproduzir

```bash
pip install -e ".[teste]"
pytest --cov=mapa_lgpd --cov-report=term-missing   # 175 testes, cobertura 99%

python benchmark/gerar_corpus.py        # gera benchmark/corpus/ (sintético, semente fixa)
python benchmark/avaliar.py             # precisão/recall -> benchmark/resultados.json
python benchmark/validacao_cruzada.py   # validação cruzada -> benchmark/validacao_cruzada.json

mapa-lgpd varrer benchmark/corpus/dados --saida benchmark/saida
python benchmark/verificar_vazamento.py # procura valores crus nos relatórios

# opcional, num ambiente separado com tarja-presidio instalado:
python benchmark/comparar_tarja.py      # -> benchmark/comparacao_tarja.json
```

Todos os dados do repositório e do corpus são **sintéticos**: nomes inventados e documentos gerados com DV calculado. Nenhum dado real foi usado.

## Contribuir

Contribuições são bem-vindas, principalmente:

- casos reais (anonimizados) de falso positivo ou falso negativo, transformados em teste;
- novos formatos de entrada (ODS, Parquet, e-mails `.eml`…);
- novos tipos (RENAVAM, NIS de outros formatos, inscrição estadual…);
- testes contra servidores PostgreSQL/MySQL reais.

Veja [CONTRIBUTING.md](CONTRIBUTING.md). Em resumo: abra uma issue, use **apenas dados sintéticos**, adicione testes e mantenha a precisão dos tipos com DV em ≥ 0,95 no `benchmark/avaliar.py`.

## Licença

[MIT](LICENSE) © Kevym Luccas
