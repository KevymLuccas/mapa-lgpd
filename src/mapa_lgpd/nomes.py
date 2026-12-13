"""Listas embutidas para a heurística de nomes de pessoas.

Os nomes estão normalizados (minúsculas, sem acento). A lista reúne prenomes
frequentes no Brasil; ela é deliberadamente limitada, então nomes raros não
serão encontrados. É uma heurística de baixa confiança.
"""

PRENOMES = frozenset(
    """
    aaron abel abigail ada adailton adalberto adao adelaide adelia ademar ademir adilson adriana
    adriano adriele agatha agnaldo agnes agostinho aguinaldo alan alana alberto alessandra
    alessandro alex alexandra alexandre alexia alice aline alisson allan almir altair alvaro amanda
    amelia ana anderson andre andrea andreia andressa andreza angela angelica angelo anita antonia
    antonio aparecida aparecido ariane arlete arthur artur augusto aurora barbara beatriz benedita
    benedito benjamin bento bernardo betania bianca brenda breno bruna bruno caio camila camilo
    carla carlos carmem carmen carolina caroline cassia cassio catarina caua cecilia celia celso
    cesar charles cicera cicero clara clarice claudia claudio cleber cleide cleiton clovis cristian
    cristiane cristiano cristina daiane daniel daniela danielle danilo dante davi david debora
    denise diana diego diogo dirce domingos douglas dulce edna edilson edmilson edson eduarda
    eduardo elaine elena eliana eliane elias elisa elisabete eliseu eloa eloisa elza emanuel
    emanuelle emerson emily enzo erica erick ester eunice evandro evelyn ezequiel fabiana fabiano
    fabio fabricio felipe fernanda fernando filipe flavia flavio francisca francisco gabriel
    gabriela gabriele geovana geraldo gerson gilberto gilmar gilson giovana giovanna giovanni
    gisele glauco gloria graziela gustavo heitor helena helio heloisa henrique hugo iago igor
    iolanda iracema irene isaac isabel isabela isabella isabelly isadora isaias israel ivan ivone
    jaqueline jefferson jessica joana joao joaquim joel jonas jonatas jorge jose josefa josiane
    josue juan julia juliana juliano julio jussara kaique karina katia kelly kevin laercio lara
    larissa laura leandro leila leonardo leticia levi lidia lilian livia lorena lorenzo luan luana
    lucas lucia luciana luciano lucimar luis luisa luiz luiza luzia maite manoel manuel manuela
    marcela marcelo marcia marcio marco marcos margarete maria mariana marilene marina mario
    marisa marlene marta mateus matheus mauricio mauro mayara melissa michel michele miguel milena
    miriam moises monica murilo natalia nathalia nelson neusa nicolas nicole nilton noemi norma
    odete olivia osvaldo otavio patricia paula paulo pedro pietra priscila priscilla rafael rafaela
    raimunda raimundo raquel rayssa rebeca regina reinaldo renan renata renato ricardo rita roberta
    roberto robson rodrigo rogerio ronaldo rosa rosana rosangela rose rosimeire rubens ruth sabrina
    samuel sandra sara sarah sebastiao sergio severino silvana silvia silvio simone sofia solange
    sonia sophia stefany suelen suely tais talita tamires tatiana tereza terezinha thais theo
    thiago tiago tomas ubirajara valdir valentina valeria valter vanderlei vanessa vera veronica
    vicente victor vilma vinicius vitor vitoria viviane wagner waldir walter wanderley washington
    wellington wesley willian wilson yago yara yasmin yuri zilda
    """.split()
)

#: Sobrenomes frequentes: aumentam um pouco a pontuação, não são obrigatórios.
SOBRENOMES = frozenset(
    """
    almeida alves andrade araujo azevedo barbosa barros batista borges cardoso carvalho castro
    cavalcanti correia costa cruz cunha dias duarte farias fernandes ferreira freitas gomes
    goncalves guimaraes lima lopes machado marques martins medeiros melo mendes miranda monteiro
    moraes moreira moura nascimento nogueira nunes oliveira pereira pinheiro pinto ramos reis
    ribeiro rocha rodrigues santana santos silva soares sousa souza teixeira vieira
    """.split()
)

CONECTORES = frozenset({"da", "de", "do", "das", "dos", "e", "d'"})
