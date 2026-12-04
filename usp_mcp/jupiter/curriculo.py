"""De "4º ano da Elétrica, Telecom" para a lista de siglas que a `turmas` busca.

A pergunta que trouxe isto (§9, 01/12/2026): "dá para filtrar as turmas por
curso e ano?". A ferramenta `turmas` recebia só siglas, e quem pergunta não
sabe as siglas do ano — sabe o curso e o semestre.

**Por que não usa o índice da `modulos`.** O índice lê ficha e grade dos 47
módulos (~102 requisições, ~20 s) e é isso que a pergunta de módulo precisa.
Aqui basta UMA grade: as duas listas de cursos da Poli dizem que currículos
existem, o texto da pessoa escolhe um, e só a grade dele é pedida. Ler as 55
grades que não são de módulo para responder uma seria o "mais vezes do que
deveria" do Invariante 5.

**O que foi medido (01/12, currículo 3032).** A grade de cada ênfase traz só a
parte dela — 7º ao 10º semestre, com uma ou outra disciplina solta no 1º, 2º
ou 4º —, e o 1º ao 6º estão no 3032/0 (Ciclo Básico). 7º + 8º somam de 13
(Computação) a 27 (Energia) disciplinas. Em Telecom, as 7 do 7º semestre têm
turma em 2027/1 e as 7 do 8º não têm nenhuma: semestre ideal par cai no
segundo semestre letivo.

**A unidade (etapa A, 03/12/2026).** A lista de cursos que a resolução lê é a de
UMA unidade: a Poli por padrão, sem consultar nada a mais, ou a que a pessoa
nomeia (`unidade="IME"`). O universo vem do `pubListarColegiado` (47 unidades,
já na allowlist) e o código da unidade só vai para a URL se estiver nele. Busca
em todas as unidades de uma vez (etapa B) custaria ~94 requisições na primeira
pergunta e não está aqui.

**Ambiguidade vira candidato, nunca escolha.** "Elétrica Telecom" casa com o
3032/3160 (Ciclo Básico) e com o 3031/160 (Grande Área), duas gerações de
currículo com o mesmo nome de ênfase. O Jupiter público não diz em qual a
pessoa está, e escolher por ela seria inventar o currículo.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .erros import ErroJupiter
from .indice import cursos_base, ler_lista
from .modulos import _CODIGO, casa, normalizar

__all__ = ["Curriculo", "DaGrade", "Unidade", "curriculos", "achar", "unidades",
           "achar_unidade", "disciplinas_dos_semestres", "resolver", "TIPOS_POR_EXTENSO"]

TIPOS_POR_EXTENSO = {"O": "obrigatória", "C": "optativa eletiva", "L": "optativa livre"}


@dataclass(frozen=True)
class Curriculo:
    codcur: str
    codhab: str
    tipo: str
    nome: str
    curso: str
    modulo: bool

    @property
    def codigo(self) -> str:
        return f"{self.codcur}/{self.codhab}"

    @property
    def rotulo(self) -> str:
        if self.curso and self.curso != self.nome:
            return f"{self.codigo} {self.nome} ({self.curso})"
        return f"{self.codigo} {self.nome}"


@dataclass(frozen=True)
class DaGrade:
    """Uma disciplina da grade: o que a saída precisa dizer ao lado da turma."""

    sigla: str
    nome: str
    semestre: int
    tipo: str


@dataclass(frozen=True)
class Unidade:
    """Uma unidade da USP, como o colegiado a publica: "Instituto de ... - ( IME )"."""

    codigo: str
    sigla: str
    nome: str

    @property
    def rotulo(self) -> str:
        return self.sigla or self.codigo


_NOME_E_SIGLA = re.compile(r"^(.*?)\s*-\s*\(\s*(.+?)\s*\)\s*$")

# A unidade que vale quando a pessoa não diz nenhuma. Não é consultada na lista:
# `modulos` e o caminho de sempre pedem a Poli sem pagar a consulta de unidades.
SIGLA_PADRAO = "EP"


def unidades(cliente) -> list[Unidade]:
    """As unidades da USP, na ordem do colegiado, com sigla e nome separados."""
    saida: list[Unidade] = []
    for c in cliente.listar_colegiados():
        bruto = str(c.get("nomclg") or "").strip()
        achou = _NOME_E_SIGLA.match(bruto)
        nome, sigla = (achou.group(1), achou.group(2)) if achou else (bruto, "")
        saida.append(Unidade(str(c["codclg"]), sigla, nome))
    return saida


def _linha_da_unidade(u: Unidade, largura: int) -> str:
    return f"  {u.sigla or '-':<{largura}} {u.codigo:>3}  {u.nome}"


def linhas_das_unidades(todas: list[Unidade]) -> list[str]:
    largura = max((len(u.sigla or "-") for u in todas), default=1)
    return [_linha_da_unidade(u, largura) for u in todas]


def achar_unidade(todas: list[Unidade], texto: str) -> Unidade:
    """A unidade que o texto descreve: o código ou a sigla exatos vencem; depois,
    o pedaço do nome. Mais de uma ou nenhuma é erro com a lista, nunca chute."""
    busca = str(texto).strip()
    exatas = [u for u in todas
              if busca == u.codigo or (u.sigla and normalizar(u.sigla) == normalizar(busca))]
    if len(exatas) == 1:
        return exatas[0]
    achadas = exatas or [u for u in todas if casa(busca, f"{u.sigla} {u.nome}")]
    if len(achadas) == 1:
        return achadas[0]
    if not achadas:
        siglas = ", ".join(sorted({u.sigla for u in todas if u.sigla}))
        raise ErroJupiter(
            f'nenhuma unidade casou com "{busca}". As siglas: {siglas}. '
            'Use unidade="listar" para ver o nome e o código de cada uma.'
        )
    raise ErroJupiter(
        f'"{busca}" casou com mais de uma unidade. Diga a sigla ou o código:\n'
        + "\n".join(linhas_das_unidades(achadas))
    )


def curriculos(cliente, unidade: Unidade | None = None) -> list[Curriculo]:
    """Todo currículo com grade nas duas listas da unidade, sem repetir par. Sem
    `unidade`, a Poli.

    `tipo` é o do link ativo da lista: o mesmo par devolve grade vazia com o
    `tipo` errado (§9, 26/10).
    """
    if unidade is None:
        pedir = cliente.obter_lista_cursos_poli
    else:
        def pedir(tipo):
            return cliente.obter_lista_cursos(unidade.codigo, tipo)
    linhas = ler_lista(pedir("N")) + ler_lista(pedir("V"))
    base = cursos_base(linhas)
    vistos: set[tuple[str, str]] = set()
    saida: list[Curriculo] = []
    for linha in linhas:
        par = (linha.codcur, linha.codhab)
        if par in vistos:
            continue
        vistos.add(par)
        saida.append(Curriculo(linha.codcur, linha.codhab, linha.tipo, linha.nome,
                               base.get(linha.codcur, ""), linha.modulo))
    return saida


def achar(todos: list[Curriculo], busca: str) -> list[Curriculo]:
    """Os currículos que o texto descreve. Código exato ("3032/3160") vence."""
    codigo = _CODIGO.match(busca)
    if codigo:
        alvo = f"{codigo.group(1)}/{codigo.group(2)}"
        return [c for c in todos if c.codigo == alvo]
    return [c for c in todos if casa(busca, f"{c.nome} {c.curso} {c.codigo}")]


def disciplinas_dos_semestres(cliente, curriculo: Curriculo,
                              semestres: list[int]) -> list[DaGrade]:
    """As disciplinas da grade nos semestres pedidos, na ordem semestre → sigla."""
    grade = cliente.grade_curricular(curriculo.codcur, curriculo.codhab, curriculo.tipo) or []
    pedidos = set(semestres)
    vistas: dict[str, DaGrade] = {}
    for registro in grade:
        try:
            semestre = int(registro.get("numsemidl") or 0)
            sigla = registro["coddis"]
        except (KeyError, TypeError, ValueError):
            raise ErroJupiter(
                f"a grade do currículo {curriculo.codigo} veio com um registro sem "
                "sigla ou sem semestre ideal legível; não montei a lista para não "
                "responder com uma grade pela metade."
            ) from None
        if semestre in pedidos and sigla not in vistas:
            vistas[sigla] = DaGrade(sigla, registro.get("nomdis") or "", semestre,
                                    registro.get("tipobg") or "?")
    return sorted(vistas.values(), key=lambda d: (d.semestre, d.sigla))


# Quantos candidatos o desempate por grade lê. Acima disso a busca está vaga
# demais, e ler 35 grades da Elétrica para escolher uma martela a USP
# (Invariante 5): a resposta pede para refinar. Era 6, e "elétrica computação"
# casa com 7 (o nome "Sistemas Computacionais" da ênfase de Eletrônica conta).
# Cada grade lida fica no cache do cliente por um semestre.
TETO_CANDIDATOS_LIDOS = 10


def _semestres_da_grade(cliente, c: Curriculo) -> list[int]:
    grade = cliente.grade_curricular(c.codcur, c.codhab, c.tipo) or []
    return sorted({int(r["numsemidl"]) for r in grade if str(r.get("numsemidl") or "").isdigit()})


def _por_extenso(semestres: list[int]) -> str:
    return ", ".join(f"{s}º" for s in semestres)


def resolver(cliente, busca: str, semestres: list[int],
             unidade: str | None = None) -> tuple[Curriculo, list[DaGrade]]:
    """O currículo que o texto descreve, e as disciplinas dele nos semestres.

    `unidade` é o texto da pessoa (sigla, código ou pedaço do nome); sem ela,
    a Poli, sem consultar a lista de unidades.

    O desempate entre candidatos é pelo DADO: fica quem tem disciplina nos
    semestres pedidos. Medido em 01/12: "Elétrica Telecom" casa com 3033/3160
    (grade publicada só até o 6º), 3031/160 (grade vazia) e 3032/3160 (7º ao
    10º) — para o 7º e o 8º, sobra um. Quando não sobra exatamente um, levanta
    `ErroJupiter` com a lista, e quem escolhe é a pessoa.
    """
    if not busca.strip():
        raise ErroJupiter("diga o curso ou a ênfase, como 'elétrica telecom' ou '3032/3160'.")
    if unidade is not None and str(unidade).strip():
        da_unidade = achar_unidade(unidades(cliente), unidade)
        rotulo_da_unidade = da_unidade.rotulo
    else:
        da_unidade, rotulo_da_unidade = None, SIGLA_PADRAO
    todos = curriculos(cliente, da_unidade)
    achados = achar(todos, busca)
    if not achados:
        if da_unidade is None:
            raise ErroJupiter(
                f'nenhum currículo de {rotulo_da_unidade} casou com "{busca}". Use o nome '
                "do curso e da ênfase ('mecânica', 'elétrica computação') ou o código "
                '(3032/3170). Sem `unidade` a busca é na Poli; para outra, passe '
                'unidade="listar" e depois unidade="IME".'
            )
        nomes = sorted({c.rotulo for c in todos if not c.modulo})
        resto = f"\n  … e mais {len(nomes) - 20}." if len(nomes) > 20 else ""
        raise ErroJupiter(
            f'nenhum currículo de {rotulo_da_unidade} casou com "{busca}". Os da unidade:\n'
            + "\n".join(f"  {n}" for n in nomes[:20]) + resto
            + "\nDiga o nome do curso ou o código (como 45052/0)."
        )
    if len(achados) > TETO_CANDIDATOS_LIDOS:
        nomes = "\n".join(f"  {c.rotulo}" for c in sorted(achados, key=lambda c: c.codigo)[:20])
        resto = f"\n  … e mais {len(achados) - 20}." if len(achados) > 20 else ""
        raise ErroJupiter(
            f'"{busca}" casou com {len(achados)} currículos — vago demais para eu ler a '
            f"grade de cada um. Diga a ênfase ou o código:\n{nomes}{resto}"
        )

    com_disciplina: list[tuple[Curriculo, list[DaGrade]]] = []
    for c in achados:
        das = disciplinas_dos_semestres(cliente, c, semestres)
        if das:
            com_disciplina.append((c, das))
    if len(com_disciplina) == 1:
        return com_disciplina[0]

    pedidos = _por_extenso(sorted(set(semestres)))
    if not com_disciplina:
        linhas = [
            f'"{busca}" casou com {len(achados)} currículo(s), e nenhum tem disciplina '
            f"no {pedidos} semestre ideal. O que cada um publica:"
        ]
        for c in achados:
            tem = _semestres_da_grade(cliente, c)
            linhas.append(f"  {c.rotulo}: " + (f"{_por_extenso(tem)} semestre" if tem
                                               else "grade vazia"))
        raise ErroJupiter("\n".join(linhas))

    linhas = [
        f'"{busca}" casou com {len(com_disciplina)} currículos que têm disciplina no '
        f"{pedidos} semestre ideal. Peça de novo com o código de um deles:"
    ]
    for c, das in com_disciplina:
        linhas.append(f"  {c.rotulo}: {len(das)} disciplinas")
    raise ErroJupiter("\n".join(linhas))
