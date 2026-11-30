"""TT1-TT24: a página de turmas, da fatia de 30/11/2026.

A pergunta: "quero as tardes livres, pegando o 4º ano e o que der do módulo".
Nenhuma ferramenta anterior sabia dia e hora de aula. Estes testes travam o
recorte de `obterTurma` (três tabelas sem âncora por turma), o cache de uma
hora (a página traz inscritos), e as duas ausências que não podem sair
parecendo resposta: "não há turma publicada" e "o layout mudou".

As fixtures são `html-turmas-*.html`, HIGIENIZADAS: cada professor virou
"Professor(a) Sintetico X". O cru com nome real segue no `.gitignore`
(`html-obterTurma-*`, item de 31/08 do BACKLOG).
"""
import pytest

from tests.git import esta_ignorado
from tests.jupiter.conftest import FIXTURES, RAIZ
from usp_mcp.anotacoes import SO_LEITURA
from usp_mcp.jupiter import cliente, ferramentas, politica, server, turmas
from usp_mcp.jupiter.erros import ConsultaNegada, ErroJupiter, RespostaInvalida

pytestmark = pytest.mark.contrato

ARQUIVOS = {
    "PTC3313": "html-turmas-PTC3313.html",
    "PSI3541": "html-turmas-PSI3541.html",
    "4323201": "html-turmas-4323201.html",
    "PSI3323": "html-turmas-PSI3323-sem-oferecimento.html",
}


def _bruto(sigla):
    return (FIXTURES / ARQUIVOS[sigla]).read_bytes()


class GetPorSigla:
    """Transporte GET falso: devolve a fixture da sigla pedida na URL e grava a URL."""

    def __init__(self, paginas=None, status=200):
        self.paginas = paginas if paginas is not None else {s: _bruto(s) for s in ARQUIVOS}
        self.status = status
        self.urls = []

    def __call__(self, url, cabecalhos):
        self.urls.append(url)
        sigla = url.rsplit("=", 1)[-1]
        return self.status, self.paginas[sigla]


def _cliente(get=None, **kw):
    return cliente.ClienteJupiter(lambda *a: (200, ""), transporte_get=get or GetPorSigla(), **kw)


# --- fixtures -----------------------------------------------------------------

@pytest.mark.politica
@pytest.mark.parametrize("sigla", sorted(ARQUIVOS))
def test_tt1_fixture_existe_e_esta_no_git(sigla):
    p = FIXTURES / ARQUIVOS[sigla]
    assert p.is_file() and p.stat().st_size > 0
    assert not esta_ignorado(p, RAIZ)


@pytest.mark.politica
@pytest.mark.parametrize("sigla", ["PTC3313", "PSI3541"])
def test_tt2_todo_professor_da_fixture_e_sintetico(sigla):
    """Se alguém recapturar sem higienizar, o nome real entra no git: este
    teste pega pelo que a fixture É, não por uma lista de nomes proibidos."""
    oferta = turmas.recortar(_bruto(sigla))
    nomes = {p for t in oferta.turmas for h in t.horarios for p in h.professores}
    assert nomes
    assert all("Sintetico" in n for n in nomes), nomes


# --- recorte ------------------------------------------------------------------

def test_tt3_cabecalho_da_turma():
    oferta = turmas.recortar(_bruto("PTC3313"))
    assert (oferta.sigla, oferta.nome) == ("PTC3313", "Sistemas de Controle")
    [t] = oferta.turmas
    assert (t.codigo, t.tipo, t.inicio, t.fim) == ("2027101", "Teórica", "01/03/2027", "07/07/2027")


def test_tt4_linha_sem_dia_e_outro_professor_do_mesmo_horario():
    """PTC3313: dois professores por horário, o segundo numa linha com dia e
    hora vazios. Ler essa linha como horário novo inventaria uma aula."""
    [t] = turmas.recortar(_bruto("PTC3313")).turmas
    assert [(h.dia, h.inicio, h.fim, len(h.professores)) for h in t.horarios] == [
        ("qui", "11:10", "12:50", 2),
        ("sex", "09:20", "11:00", 2),
    ]


def test_tt5_reserva_fica_sob_a_categoria_dela():
    [t] = turmas.recortar(_bruto("PSI3541")).turmas
    por_categoria = {v.categoria: v for v in t.vagas}
    livre = por_categoria["Optativa Livre"]
    assert (livre.vagas, livre.inscritos) == (20, 1)
    assert [(r.para, r.vagas) for r in livre.reservas] == [
        ("EP - para toda a Unidade", 10),
        ("Qualquer Unidade da USP", 10),
    ]
    assert por_categoria["Optativa Eletiva"].vagas == 29


def test_tt6_pendente_com_traco_nao_vira_zero():
    """'Alunos Especiais' traz '-' em pendentes: não há o número, e zero seria
    inventá-lo."""
    [t] = turmas.recortar(_bruto("PSI3541")).turmas
    especiais = next(v for v in t.vagas if v.categoria == "Alunos Especiais")
    assert especiais.pendentes is None


def test_tt7_todas_as_turmas_sao_recortadas():
    """4323201 tem 13 turmas, todas práticas e sem professor publicado. O
    recorte não pode parar na primeira (Invariante 7)."""
    oferta = turmas.recortar(_bruto("4323201"))
    assert len(oferta.turmas) == 13
    assert all(t.horarios and not t.horarios[0].professores for t in oferta.turmas)
    assert "Veteranos" in oferta.turmas[0].observacoes


def test_tt8_sem_oferecimento_e_excecao_propria():
    with pytest.raises(turmas.SemOferecimento):
        turmas.recortar(_bruto("PSI3323"))


def test_tt9_layout_mudado_e_erro_e_nao_zero_turma():
    """A página diz ter lista de turmas e o recorte não acha nenhuma: isso é
    layout novo, e devolver lista vazia diria 'não tem turma'."""
    pagina = b"<title>Jupiterweb</title> Lista de Turmas oferecidas <div>nada aqui</div>"
    with pytest.raises(ValueError):
        turmas.recortar(pagina)


# --- política e cliente -------------------------------------------------------

@pytest.mark.politica
def test_tt10_obterturma_esta_na_allowlist_e_o_resto_nao():
    assert politica.decidir_caminho("obterTurma").permitida
    assert not politica.decidir_caminho("jupCarreira").permitida


def test_tt11_a_sigla_enviada_e_a_pedida_e_vai_escapada():
    get = GetPorSigla({"PTC3313": _bruto("PTC3313"), "A%23B": _bruto("PSI3323")})
    c = _cliente(get)
    c.obter_turmas("PTC3313")
    c.obter_turmas("A#B")
    assert get.urls == [
        "https://uspdigital.usp.br/jupiterweb/obterTurma?sgldis=PTC3313",
        "https://uspdigital.usp.br/jupiterweb/obterTurma?sgldis=A%23B",
    ]


def test_tt12_cache_de_turmas_vence_em_uma_hora():
    """A REGRA, com relógio injetado: dentro da hora não volta à USP, depois
    volta. Um semestre de cache entregaria a contagem de inscritos do 1º dia."""
    agora = [0.0]
    get = GetPorSigla()
    c = _cliente(get, relogio=lambda: agora[0])
    c.obter_turmas("PTC3313")
    agora[0] = cliente.TTL_TURMAS - 1
    c.obter_turmas("PTC3313")
    assert len(get.urls) == 1
    agora[0] = cliente.TTL_TURMAS + 1
    c.obter_turmas("PTC3313")
    assert len(get.urls) == 2
    assert cliente.TTL_TURMAS <= 60 * 60


def test_tt13_o_ttl_curto_nao_vaza_para_requisitos():
    """O TTL de uma hora é da página de turmas. Requisitos seguem no semestre."""
    agora = [0.0]
    pagina_req = b"<title>Jupiterweb</title> Requisito"
    urls = []

    def get(url, cab):
        urls.append(url)
        return 200, pagina_req

    c = cliente.ClienteJupiter(lambda *a: (200, ""), transporte_get=get, relogio=lambda: agora[0])
    c.obter_requisitos("PTC3314")
    agora[0] = cliente.TTL_TURMAS * 10
    c.obter_requisitos("PTC3314")
    assert len(urls) == 1


def test_tt14_pagina_sem_marca_e_erro_e_nao_vai_ao_cache():
    manutencao = b"<title>Jupiterweb</title> Sistema em manutencao"
    get = GetPorSigla({"PTC3313": manutencao})
    c = _cliente(get)
    with pytest.raises(RespostaInvalida, match="NÃO leia"):
        c.obter_turmas("PTC3313")
    with pytest.raises(RespostaInvalida):
        c.obter_turmas("PTC3313")
    assert len(get.urls) == 2


def test_tt15_status_fora_de_200_e_erro():
    with pytest.raises(RespostaInvalida, match="HTTP 500"):
        _cliente(GetPorSigla(status=500)).obter_turmas("PTC3313")


# --- ferramenta ---------------------------------------------------------------

def test_tt16_varias_siglas_numa_chamada_sem_repetir_requisicao():
    get = GetPorSigla()
    r = ferramentas.turmas(["ptc3313", "PSI3541", " PTC3313 "], cliente=_cliente(get))
    assert [d["sigla"] for d in r["disciplinas"]] == ["PTC3313", "PSI3541"]
    assert len(get.urls) == 2


def test_tt17_texto_com_virgula_tambem_vale():
    r = ferramentas.turmas("PTC3313, PSI3541", cliente=_cliente())
    assert [d["sigla"] for d in r["disciplinas"]] == ["PTC3313", "PSI3541"]


def test_tt18_sem_oferecimento_vira_aviso_e_nao_lista_vazia():
    r = ferramentas.turmas(["PSI3323"], cliente=_cliente())
    assert r["disciplinas"] == [{"sigla": "PSI3323", "situacao": "sem_oferecimento"}]
    assert any("NÃO conclua" in a for a in r["avisos"])


def test_tt19_uma_sigla_ruim_nao_derruba_as_outras():
    paginas = {"PTC3313": _bruto("PTC3313"), "XYZ": b"<title>Jupiterweb</title> manutencao"}
    r = ferramentas.turmas(["PTC3313", "XYZ"], cliente=_cliente(GetPorSigla(paginas)))
    situacoes = {d["sigla"]: d["situacao"] for d in r["disciplinas"]}
    assert situacoes == {"PTC3313": "com_turma", "XYZ": "erro"}


def test_tt20_todas_ruins_sobe_o_erro():
    paginas = {"XYZ": b"<title>Jupiterweb</title> manutencao"}
    with pytest.raises(RespostaInvalida):
        ferramentas.turmas(["XYZ"], cliente=_cliente(GetPorSigla(paginas)))


def test_tt21_teto_de_siglas_e_dito_no_erro():
    demais = [f"AAA{i:04d}" for i in range(ferramentas.MAX_SIGLAS_TURMAS + 1)]
    with pytest.raises(ErroJupiter, match="teto"):
        ferramentas.turmas(demais, cliente=_cliente())
    with pytest.raises(ErroJupiter, match="nenhuma sigla"):
        ferramentas.turmas([], cliente=_cliente())


# --- fronteira ----------------------------------------------------------------

def test_tt22_a_ferramenta_e_anunciada_so_leitura_com_teto_no_schema():
    descritor = {f["name"]: f for f in server.listar_ferramentas()}["turmas"]
    assert descritor["annotations"] == SO_LEITURA
    siglas = descritor["inputSchema"]["properties"]["siglas"]
    assert siglas["maxItems"] == ferramentas.MAX_SIGLAS_TURMAS
    assert "horário" in descritor["description"]


def test_tt23_saida_poe_o_horario_na_linha_da_turma_e_marca_o_responsavel():
    texto = server.chamar_ferramenta(
        "turmas", {"siglas": ["PTC3313", "PSI3541"]}, cliente=_cliente()
    )
    assert "2027101 Teórica · qui 11:10–12:50, sex 09:20–11:00" in texto
    assert "Professor(a) Sintetico A (responsável)" in texto
    assert "(R)" not in texto
    # PSI3541: Obrigatória com 0 vaga e 0 inscrito sai, e a saída diz que saiu.
    assert "+1 categoria(s) com zero vaga" in texto
    assert "1 inscrito " in texto or "1 inscrito (" in texto


def test_tt24_saida_e_pequena_frente_ao_cru():
    """Invariante 8: o cru de 4323201 tem 114 kB; o que sobe é uma fração."""
    texto = server.chamar_ferramenta("turmas", {"siglas": ["4323201"]}, cliente=_cliente())
    assert len(texto.encode()) < len(_bruto("4323201")) * 0.06
