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

**Ambiguidade vira candidato, nunca escolha.** "Elétrica Telecom" casa com o
3032/3160 (Ciclo Básico) e com o 3031/160 (Grande Área), duas gerações de
currículo com o mesmo nome de ênfase. O Jupiter público não diz em qual a
pessoa está, e escolher por ela seria inventar o currículo.
"""
from __future__ import annotations

from dataclasses import dataclass

from .erros import ErroJupiter
from .indice import cursos_base, ler_lista
from .modulos import _CODIGO, casa

__all__ = ["Curriculo", "DaGrade", "curriculos", "achar", "disciplinas_dos_semestres", "resolver",
           "TIPOS_POR_EXTENSO"]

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


def curriculos(cliente) -> list[Curriculo]:
    """Todo currículo com grade nas duas listas da Poli, sem repetir par.

    `tipo` é o do link ativo da lista: o mesmo par devolve grade vazia com o
    `tipo` errado (§9, 26/10).
    """
    linhas = (ler_lista(cliente.obter_lista_cursos_poli("N"))
              + ler_lista(cliente.obter_lista_cursos_poli("V")))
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


def resolver(cliente, busca: str, semestres: list[int]) -> tuple[Curriculo, list[DaGrade]]:
    """O currículo que o texto descreve, e as disciplinas dele nos semestres.

    O desempate entre candidatos é pelo DADO: fica quem tem disciplina nos
    semestres pedidos. Medido em 01/12: "Elétrica Telecom" casa com 3033/3160
    (grade publicada só até o 6º), 3031/160 (grade vazia) e 3032/3160 (7º ao
    10º) — para o 7º e o 8º, sobra um. Quando não sobra exatamente um, levanta
    `ErroJupiter` com a lista, e quem escolhe é a pessoa.
    """
    if not busca.strip():
        raise ErroJupiter("diga o curso ou a ênfase, como 'elétrica telecom' ou '3032/3160'.")
    todos = curriculos(cliente)
    achados = achar(todos, busca)
    if not achados:
        raise ErroJupiter(
            f'nenhum currículo da Poli casou com "{busca}". Use o nome do curso e da '
            "ênfase ('mecânica', 'elétrica computação') ou o código (3032/3170). Só a "
            "Poli está coberta por esta busca."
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
