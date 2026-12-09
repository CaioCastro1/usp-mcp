#!/usr/bin/env bash
# Instalador do usp-mcp para Mac e Linux: o caminho rápido do README, sem
# precisar de um assistente para seguir a mensagem.
#
# Uso:
#   curl -fsSL https://raw.githubusercontent.com/CaioCastro1/usp-mcp/main/install.sh | bash
#   bash install.sh                  # o mesmo, a partir do arquivo baixado
#   bash install.sh --desinstalar    # direto para a desinstalação
#   bash install.sh --ajuda
#
# Rodado de novo com o usp-mcp já instalado, ele oferece atualizar e reparar,
# ou desinstalar. O Windows tem o seu, ao lado deste: install.ps1.
#
# O QUE ELE FAZ: os seis passos das mensagens "No Mac" e "No Linux" do README,
# na mesma ordem e com os mesmos comandos, para que os dois caminhos não
# contem histórias diferentes:
#   1. Python 3.11+ e git. Se faltar, oferece instalar: brew no Mac; apt, dnf
#      ou pacman no Linux, com sudo.
#   2. git clone em ~/usp-mcp, venv em ~/usp-mcp/.venv, pip install -e, e o
#      .env copiado do .env.example, nunca por cima de um .env que já existe.
#   3. --auto-verificar nos três servidores, que é offline e não usa a chave.
#   4. claude mcp add, no escopo de usuário, com o caminho completo.
#   5. A chave do e-Disciplinas pelo scripts/token.sh, se a pessoa quiser.
#   6. A conferência do moodle de novo, e o resumo.
#
# AS TRÊS REGRAS QUE ELE NÃO QUEBRA
#   - Senha é da pessoa. sudo e o instalador do Homebrew só rodam depois de um
#     "sim" explícito, no terminal dela. O script nunca lê nem guarda a senha.
#   - A chave do e-Disciplinas não aparece na tela (Invariante 3). O único
#     teste sobre ela é o "presente/AUSENTE" do --auto-verificar, e o .env que
#     já existe nunca é sobrescrito.
#   - Só se apaga o que é do usp-mcp. A desinstalação confere que a pasta é um
#     clone dele (pyproject.toml com name = "usp-mcp") antes de qualquer rm, e
#     avisa quando há mudança local no código.
#
# POR QUE TUDO MORA EM FUNÇÕES, E principal() SÓ É CHAMADA NA ÚLTIMA LINHA
#   Com `curl ... | bash`, o bash lê o script pelo mesmo stdin por onde a
#   pessoa responderia às perguntas. Daí duas coisas: as perguntas precisam ler
#   do /dev/tty; e um `exec </dev/tty` no meio do arquivo faria o bash ler o
#   RESTO DO SCRIPT do teclado. Chamar `principal </dev/tty` só no fim resolve
#   as duas, e de quebra impede que um download cortado rode pela metade: sem a
#   última linha, nada roda. Sem terminal nenhum (a suíte, o CI), as respostas
#   vêm do stdin mesmo.
#
# COMPATÍVEL COM O BASH 3.2, que é o /bin/bash do macOS: sem array
# associativo, sem ${var,,}, sem mapfile. tests/test_instalador.py reprova o
# que é de bash 4.

set -u
set -o pipefail

REPO_URL="https://github.com/CaioCastro1/usp-mcp.git"
URL_INSTALADOR="https://raw.githubusercontent.com/CaioCastro1/usp-mcp/main/install.sh"
URL_ISSUES="https://github.com/CaioCastro1/usp-mcp/issues"
SERVIDORES="rucard jupiter moodle"

# Preenchidos em principal() e nos passos.
SISTEMA=""      # mac | linux
DESTINO=""
VENV=""
VENV_PY=""
PY=""
BREW=""
ESCOLHA=""
REGISTRO=""     # claude | nenhum

# ------------------------------------------------------------------ saída

if [ -t 1 ] && [ "${TERM:-dumb}" != dumb ]; then
  NEGRITO=$'\033[1m'; VERDE=$'\033[32m'; AMARELO=$'\033[33m'; VERMELHO=$'\033[31m'; FIM=$'\033[0m'
else
  NEGRITO=""; VERDE=""; AMARELO=""; VERMELHO=""; FIM=""
fi

titulo() { printf '\n%s%s%s\n' "$NEGRITO" "$1" "$FIM"; }
info()   { printf '  %s\n' "$1"; }
ok()     { printf '  %s✔%s %s\n' "$VERDE" "$FIM" "$1"; }
aviso()  { printf '  %s!%s %s\n' "$AMARELO" "$FIM" "$1"; }

# falha "mensagem" ["linha extra" ...]: para tudo, com a causa (Invariante 6).
falha() {
  printf '\n  %s✘ %s%s\n' "$VERMELHO" "$1" "$FIM" >&2
  shift
  local linha
  for linha in "$@"; do printf '    %s\n' "$linha" >&2; done
  exit 1
}

# ------------------------------------------------------------- perguntas

# perguntar_sn "pergunta" s|n — devolve 0 para sim. Enter vale o padrão.
perguntar_sn() {
  local pergunta="$1" padrao="$2" opcoes resposta
  if [ "$padrao" = s ]; then opcoes="[S/n]"; else opcoes="[s/N]"; fi
  while :; do
    printf '\n  %s %s ' "$pergunta" "$opcoes"
    if ! IFS= read -r resposta; then
      printf '\n'
      falha "Não consegui ler a sua resposta (a entrada acabou). Parei aqui."
    fi
    [ -z "$resposta" ] && resposta="$padrao"
    case "$resposta" in
      s|S|sim|Sim|SIM|y|Y|yes) return 0 ;;
      n|N|nao|não|Nao|Não|NAO|NÃO|no) return 1 ;;
      *) info "Responda s (sim) ou n (não)." ;;
    esac
  done
}

# escolher N — lê um número de 1 a N em ESCOLHA.
escolher() {
  while :; do
    printf '\n  Escolha [1-%s]: ' "$1"
    if ! IFS= read -r ESCOLHA; then
      printf '\n'
      falha "Não consegui ler a sua resposta (a entrada acabou). Parei aqui."
    fi
    case "$ESCOLHA" in
      ''|*[!0-9]*) ;;
      *) if [ "$ESCOLHA" -ge 1 ] && [ "$ESCOLHA" -le "$1" ]; then return 0; fi ;;
    esac
    info "Digite um número de 1 a $1."
  done
}

pausar() {
  printf '\n  %s ' "$1"
  IFS= read -r _ || falha "Não consegui ler a sua resposta (a entrada acabou). Parei aqui."
}

# ------------------------------------------------------------- o sistema

detectar_sistema() {
  case "$(uname -s)" in
    Darwin) SISTEMA=mac ;;
    Linux)  SISTEMA=linux ;;
    *) falha "Este instalador é para Mac e Linux." \
         "No Windows, abra o PowerShell e rode:" \
         "  irm https://raw.githubusercontent.com/CaioCastro1/usp-mcp/main/install.ps1 | iex" ;;
  esac
}

# Pelo kernel, e não por /proc/version: a suíte dubla o `uname`, e um arquivo
# do sistema ela não dubla.
eh_wsl() {
  [ "$SISTEMA" = linux ] || return 1
  case "$(uname -r)" in *[Mm]icrosoft*|*WSL*) return 0 ;; *) return 1 ;; esac
}

# No Mac sem as ferramentas de linha de comando da Apple, /usr/bin/python3 e
# /usr/bin/git são atalhos que abrem a janela "instalar ferramentas". Rodá-los
# só para perguntar a versão abriria essa janela sem ninguém ter pedido.
eh_atalho_do_mac() {
  [ "$SISTEMA" = mac ] || return 1
  case "$1" in
    /usr/bin/python3|/usr/bin/git) ! xcode-select -p >/dev/null 2>&1 ;;
    *) return 1 ;;
  esac
}

# O primeiro Python 3.11+ do PATH. `python3` primeiro, porque é o que o README
# manda conferir; os de versão no nome cobrem a distribuição em que o python3
# padrão é antigo mas um mais novo foi instalado ao lado.
achar_python() {
  PY=""
  local nome caminho
  for nome in python3 python3.15 python3.14 python3.13 python3.12 python3.11 python; do
    caminho="$(command -v "$nome" 2>/dev/null)" || continue
    eh_atalho_do_mac "$caminho" && continue
    if "$caminho" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; then
      PY="$caminho"
      return 0
    fi
  done
  return 1
}

tem_git() {
  local caminho
  caminho="$(command -v git 2>/dev/null)" || return 1
  eh_atalho_do_mac "$caminho" && return 1
  git --version >/dev/null 2>&1
}

python_antigo() {
  local caminho
  caminho="$(command -v python3 2>/dev/null)" || return 0
  eh_atalho_do_mac "$caminho" && return 0
  printf ' O python3 daqui é o %s, antigo demais.' \
    "$("$caminho" -c 'import platform; print(platform.python_version())' 2>/dev/null)"
}

eh_nosso() {
  [ -f "$DESTINO/pyproject.toml" ] && grep -q '^name = "usp-mcp"' "$DESTINO/pyproject.toml"
}

pasta_vazia() {
  [ -d "$1" ] && [ -z "$(ls -A "$1" 2>/dev/null)" ]
}

# Pelo que o --auto-verificar diz (forma, nunca valor), e sem pipe: com
# pipefail, um `| grep -q` que sai cedo vira SIGPIPE no Python e um "ausente"
# falso.
chave_presente() {
  local saida
  [ -x "$VENV_PY" ] || return 1
  saida="$(cd "$HOME" && "$VENV_PY" -m usp_mcp.moodle.server --auto-verificar 2>/dev/null)" || return 1
  grep -q 'MOODLE_TOKEN *: *presente' <<<"$saida"
}

# --------------------------------------------- passo 1: Python e git

# rodar_como_admin "apt" "apt-get install pacotes": sudo com a pessoa avisada,
# e só depois do sim dela.
rodar_como_admin() {
  local gerenciador="$1" comando="$2" prefixo="sudo "
  [ "$(id -u)" = 0 ] && prefixo=""

  if [ -n "$prefixo" ] && ! command -v sudo >/dev/null 2>&1; then
    aviso "Este computador não tem o sudo. Rode como administrador (root):"
    info "    $comando"
    pausar "Aperte Enter quando tiver terminado."
    return
  fi

  info "O comando que instala é:"
  info ""
  info "    ${prefixo}${comando}"
  info ""
  info "Ele usa o $gerenciador, o instalador de programas da sua distribuição."
  if [ -n "$prefixo" ]; then
    info "O sudo roda um comando como administrador e vai pedir a SUA senha. Quem"
    info "digita é você, aqui; o instalador não vê nem guarda a senha. Enquanto você"
    info "digita, nada aparece na tela, e isso é normal."
  fi
  if perguntar_sn "Rodar esse comando agora?" s; then
    # shellcheck disable=SC2086 # os pacotes são palavras soltas, de propósito
    if [ -n "$prefixo" ]; then sudo $comando; else $comando; fi \
      || aviso "O comando terminou com erro (a mensagem está acima)."
  else
    info "Tudo bem. Rode o comando acima em outro terminal e volte aqui."
    pausar "Aperte Enter quando tiver terminado."
  fi
}

instalar_requisitos_linux() {
  local falta_py="$1" falta_git="$2" pacotes=""
  if command -v apt-get >/dev/null 2>&1; then
    [ "$falta_py" = 1 ] && pacotes="python3 python3-venv"
    [ "$falta_git" = 1 ] && pacotes="${pacotes:+$pacotes }git"
    rodar_como_admin apt "apt-get install $pacotes"
  elif command -v dnf >/dev/null 2>&1; then
    [ "$falta_py" = 1 ] && pacotes="python3"
    [ "$falta_git" = 1 ] && pacotes="${pacotes:+$pacotes }git"
    rodar_como_admin dnf "dnf install $pacotes"
  elif command -v pacman >/dev/null 2>&1; then
    [ "$falta_py" = 1 ] && pacotes="python"
    [ "$falta_git" = 1 ] && pacotes="${pacotes:+$pacotes }git"
    rodar_como_admin pacman "pacman -S --needed $pacotes"
  else
    aviso "Não reconheci o instalador de programas desta distribuição (procurei apt, dnf e pacman)."
    info "Instale o Python 3.11 ou mais novo e o git pelo jeito da sua distribuição."
    pausar "Aperte Enter quando tiver terminado."
  fi
}

achar_brew() {
  BREW="$(command -v brew 2>/dev/null)" || BREW=""
  if [ -z "$BREW" ]; then
    local candidato
    for candidato in /opt/homebrew/bin/brew /usr/local/bin/brew; do
      if [ -x "$candidato" ]; then BREW="$candidato"; break; fi
    done
  fi
  [ -n "$BREW" ] || return 1
  # Logo depois de instalado, o brew ainda não está no PATH desta sessão.
  eval "$("$BREW" shellenv)"
}

instalar_requisitos_mac() {
  local falta_py="$1" falta_git="$2" formulas=""
  [ "$falta_py" = 1 ] && formulas="python"
  [ "$falta_git" = 1 ] && formulas="${formulas:+$formulas }git"

  if achar_brew; then
    info "O Homebrew, o instalador de programas mais usado no Mac, já está aqui."
    info "O comando é:  brew install $formulas   (não pede senha)"
    if perguntar_sn "Rodar agora?" s; then
      # shellcheck disable=SC2086
      "$BREW" install $formulas || aviso "O brew terminou com erro (a mensagem está acima)."
    else
      info "Tudo bem. Rode o comando em outro terminal e volte aqui."
      pausar "Aperte Enter quando tiver terminado."
    fi
    return
  fi

  info "Este Mac não tem o Homebrew, o instalador de programas mais usado no Mac."
  info "Instalar o próprio Homebrew pede a sua senha de administrador, e quem digita é você."
  info ""
  info "1) Instalar o Homebrew agora (o instalador oficial, de brew.sh) e depois: $formulas"
  info "2) Sem Homebrew: o Python pelo site python.org e o git pelas ferramentas da Apple"
  info "3) Sair"
  escolher 3
  case "$ESCOLHA" in
    1)
      info "Abrindo o instalador oficial do Homebrew. Ele explica o que vai fazer e pede a senha."
      /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)" \
        || aviso "O instalador do Homebrew terminou com erro (a mensagem está acima)."
      if achar_brew; then
        # shellcheck disable=SC2086
        "$BREW" install $formulas || aviso "O brew terminou com erro (a mensagem está acima)."
      fi
      ;;
    2)
      if [ "$falta_git" = 1 ]; then
        info "Vou abrir a janela da Apple que instala as ferramentas de linha de comando, que trazem o git."
        xcode-select --install >/dev/null 2>&1 || true
      fi
      if [ "$falta_py" = 1 ]; then
        info "Vou abrir a página de downloads do python.org. Baixe o instalador do Python 3"
        info "mais novo e siga as telas. No fim, abra a pasta Aplicativos > Python 3.x e dê"
        info "dois cliques em \"Install Certificates.command\"."
        open "https://www.python.org/downloads/macos/" >/dev/null 2>&1 || true
      fi
      pausar "Aperte Enter quando as instalações tiverem terminado."
      ;;
    3) falha "Instalação interrompida no passo 1. Nada foi instalado." ;;
  esac
}

passo_1_requisitos() {
  titulo "Passo 1 de 6 — Python e git"
  info "O usp-mcp é escrito em Python (precisa do 3.11 ou mais novo), e o git é o"
  info "programa que baixa o projeto."

  local tentativas=0 falta_py falta_git
  while :; do
    falta_py=0; falta_git=0
    achar_python || falta_py=1
    tem_git || falta_git=1
    if [ "$falta_py" = 0 ] && [ "$falta_git" = 0 ]; then
      ok "Python $("$PY" -c 'import platform; print(platform.python_version())') em $PY"
      ok "$(git --version)"
      return 0
    fi

    [ "$falta_py" = 1 ] && aviso "Falta o Python 3.11 ou mais novo.$(python_antigo)"
    [ "$falta_git" = 1 ] && aviso "Falta o git."

    tentativas=$((tentativas + 1))
    if [ "$tentativas" -gt 1 ] && ! perguntar_sn "Ainda falta. Tentar de novo?" s; then
      falha "Instalação interrompida no passo 1. Nada foi instalado." \
        "Quando o Python 3.11+ e o git estiverem instalados, rode o instalador de novo."
    fi
    if [ "$SISTEMA" = mac ]; then
      instalar_requisitos_mac "$falta_py" "$falta_git"
    else
      instalar_requisitos_linux "$falta_py" "$falta_git"
    fi
  done
}

# ------------------------------------------- passo 2: baixar e instalar

criar_venv() {
  if "$PY" -m venv "$VENV"; then
    ok "ambiente isolado criado"
    return
  fi
  rm -rf "$VENV"

  # No Debian e no Ubuntu o venv vem num pacote à parte, e o erro do Python
  # fala de "ensurepip", que não diz nada a quem não programa.
  if [ "$SISTEMA" = linux ] && command -v apt-get >/dev/null 2>&1; then
    local pacote
    pacote="$("$PY" -c 'import sys; print("python3.%d-venv" % sys.version_info[1])')"
    aviso "Este Python não consegue criar o ambiente isolado sozinho. No Debian e no"
    aviso "Ubuntu isso vem num pacote à parte, o $pacote."
    rodar_como_admin apt "apt-get install $pacote"
    if "$PY" -m venv "$VENV"; then
      ok "ambiente isolado criado"
      return
    fi
    rm -rf "$VENV"
  fi
  falha "Não consegui criar o ambiente isolado em $VENV." "A mensagem do Python está logo acima."
}

passo_2_instalar() {
  local modo="$1" nome
  titulo "Passo 2 de 6 — baixar e instalar"

  if [ "$modo" = novo ]; then
    info "Baixando o projeto para $DESTINO ..."
    git clone "$REPO_URL" "$DESTINO" \
      || falha "O git não conseguiu baixar o projeto." "Confira a internet e rode o instalador de novo."
  elif [ -d "$DESTINO/.git" ]; then
    info "Atualizando o projeto em $DESTINO ..."
    git -C "$DESTINO" pull --ff-only \
      || aviso "Não consegui atualizar (sem internet, ou há mudanças locais). Sigo com a versão que já está aí."
  fi
  ok "projeto em $DESTINO"

  info "Agora, um ambiente isolado (venv: uma pasta com um Python só do projeto, que"
  info "não mexe no Python nem nos programas do computador) em $VENV."
  if [ -x "$VENV_PY" ] && "$VENV_PY" -c 'import sys' >/dev/null 2>&1; then
    ok "o ambiente isolado já existia"
  else
    # Um venv cujo Python sumiu (o brew atualizou, por exemplo) não tem conserto
    # por dentro: recria-se.
    rm -rf "$VENV"
    criar_venv
  fi

  info "Instalando o usp-mcp nele. Baixa as dependências, e pode levar um minuto..."
  "$VENV_PY" -m pip install --disable-pip-version-check --quiet -e "$DESTINO" \
    || falha "A instalação do pacote falhou (a mensagem do pip está acima)."
  for nome in $SERVIDORES token; do
    [ -x "$VENV/bin/usp-mcp-$nome" ] \
      || falha "A instalação terminou, mas não criou o comando usp-mcp-$nome." \
           "Abra uma issue com a saída acima: $URL_ISSUES"
  done
  ok "instalados: usp-mcp-rucard, usp-mcp-jupiter, usp-mcp-moodle e usp-mcp-token"

  if [ -f "$DESTINO/.env" ]; then
    ok "o arquivo de configuração (.env) já existia, e ficou como estava"
  else
    cp "$DESTINO/.env.example" "$DESTINO/.env" || falha "Não consegui criar $DESTINO/.env."
    ok "criei o arquivo de configuração $DESTINO/.env"
  fi
}

# ------------------------------------------------- passo 3: conferir

passo_3_conferir() {
  local s saida
  titulo "Passo 3 de 6 — conferir os três servidores"
  info "Uma conferência que não usa internet nem a chave: lista as ferramentas e"
  info "olha a configuração."
  for s in $SERVIDORES; do
    if saida="$(cd "$HOME" && "$VENV_PY" -m "usp_mcp.$s.server" --auto-verificar 2>&1)"; then
      ok "usp-$s"
    else
      printf '%s\n' "$saida" | sed 's/^/      /' >&2
      falha "A conferência do usp-$s falhou (a saída está acima)." \
        "Se não souber o que fazer, abra uma issue com essa saída: $URL_ISSUES"
    fi
  done
  if chave_presente; then
    ok "a chave do e-Disciplinas já está configurada"
  else
    info "O usp-moodle avisa que a chave do e-Disciplinas (MOODLE_TOKEN) está AUSENTE."
    info "É o esperado: ela é o passo 5."
  fi
}

# ------------------------------------------------ passo 4: registrar

caminho_config_desktop() {
  if [ "$SISTEMA" = mac ]; then
    printf '%s' "$HOME/Library/Application Support/Claude/claude_desktop_config.json"
  else
    printf '%s' "$HOME/.config/Claude/claude_desktop_config.json"
  fi
}

mostrar_registro_manual() {
  local s
  info ""
  info "Quando tiver o Claude Code, rode o instalador de novo, ou estes três comandos:"
  info ""
  for s in $SERVIDORES; do
    info "    claude mcp add usp-$s --scope user -- $VENV/bin/usp-mcp-$s"
  done
  info ""
  info "No Claude Desktop (o chat no aplicativo de computador), a configuração mora no arquivo"
  info "    $(caminho_config_desktop)"
  info "e as três linhas abaixo entram dentro do \"mcpServers\". Se o arquivo estiver vazio:"
  info ""
  info "    {"
  info "      \"mcpServers\": {"
  info "        \"usp-rucard\": { \"command\": \"$VENV/bin/usp-mcp-rucard\" },"
  info "        \"usp-jupiter\": { \"command\": \"$VENV/bin/usp-mcp-jupiter\" },"
  info "        \"usp-moodle\": { \"command\": \"$VENV/bin/usp-mcp-moodle\" }"
  info "      }"
  info "    }"
  info ""
  info "Se ele já tiver alguma coisa, não troque o conteúdo: acrescente as três linhas"
  info "usp- dentro do \"mcpServers\" que já existe, separadas por vírgula. A seção"
  info "Instalando do README explica com calma."
}

passo_4_registrar() {
  local s
  titulo "Passo 4 de 6 — conectar ao Claude Code"
  info "O assistente precisa saber que os três servidores existem. MCP é o padrão que"
  info "os assistentes usam para falar com ferramentas como estas."

  if ! command -v claude >/dev/null 2>&1; then
    REGISTRO=nenhum
    aviso "Não achei o Claude Code (o comando claude) neste computador."
    mostrar_registro_manual
    return
  fi

  info "Registrando no escopo de usuário, que faz o registro valer em qualquer pasta,"
  info "e não só nesta."
  for s in $SERVIDORES; do
    # Remover antes faz a mesma linha servir para instalar e para reparar: o
    # `add` recusa um nome que já existe.
    claude mcp remove "usp-$s" --scope user >/dev/null 2>&1 || true
    claude mcp add "usp-$s" --scope user -- "$VENV/bin/usp-mcp-$s" >/dev/null \
      || falha "O Claude Code recusou o registro do usp-$s (a mensagem está acima)."
    ok "usp-$s"
  done
  REGISTRO=claude
}

# ---------------------------------------------------- passo 5: a chave

passo_5_chave() {
  titulo "Passo 5 de 6 — a chave do e-Disciplinas"
  info "Bandejão e JupiterWeb já funcionam. O e-Disciplinas mostra as SUAS"
  info "disciplinas, então precisa de uma chave pessoal (token: uma senha só para"
  info "programas, que dá para cancelar no site). Ela fica só neste computador, no"
  info "arquivo .env, e nunca aparece na tela."

  if chave_presente; then
    if ! perguntar_sn "Já existe uma chave guardada. Quer trocar por uma nova?" n; then
      ok "mantive a chave que já estava"
      return
    fi
  elif ! perguntar_sn "Obter a chave agora? Leva uns dois minutos, no navegador logado na Senha Única." s; then
    info "Tudo bem. Quando quiser, rode:  $DESTINO/scripts/token.sh"
    return
  fi

  info ""
  info "O programa da chave guia um passo por vez. O que importa na página que ele abre"
  info "é o link azul \"Clique aqui se a aplicação não abrir automaticamente\": clique nele"
  info "com o botão DIREITO e escolha \"copiar endereço do link\". O botão esquerdo não"
  info "copia nada, só tenta abrir o aplicativo do Moodle."
  if bash "$DESTINO/scripts/token.sh"; then
    ok "o programa da chave terminou"
  else
    aviso "O programa da chave terminou sem guardar. Dá para tentar de novo quando quiser:"
    info "    $DESTINO/scripts/token.sh"
  fi
}

# ------------------------------------------------- passo 6: o resumo

passo_6_resumo() {
  titulo "Passo 6 de 6 — conferência final"
  if chave_presente; then
    ok "e-Disciplinas: a chave está presente"
  else
    aviso "e-Disciplinas: ainda sem chave. Quando quiser:  $DESTINO/scripts/token.sh"
  fi

  titulo "Pronto. O usp-mcp está instalado em $DESTINO."
  if [ "$REGISTRO" = claude ]; then
    info "Feche e abra o Claude Code: é aí que os três servidores passam a existir para"
    info "ele. Depois pergunte, por exemplo: \"o que tem no bandejão hoje?\""
  else
    info "Falta conectar a um assistente: os comandos estão no passo 4, acima."
  fi
  info ""
  info "Para atualizar, reparar ou desinstalar, rode o instalador de novo:"
  if [ -f "$DESTINO/install.sh" ]; then
    info "    bash $DESTINO/install.sh"
  else
    info "    curl -fsSL $URL_INSTALADOR | bash"
  fi
}

# ------------------------------------------------------ desinstalar

desinstalar() {
  local s mudancas apagar_cache=0 cache="$HOME/.cache/usp-mcp"
  titulo "Desinstalar o usp-mcp"

  # Já conferido em principal(); repetido aqui porque é a linha antes do rm.
  eh_nosso || falha "$DESTINO não é uma instalação do usp-mcp. Não vou apagar nada."
  case "$DESTINO" in
    ""|/|"$HOME"|"$HOME/") falha "Recuso apagar '$DESTINO'." ;;
  esac

  if [ -d "$DESTINO/.git" ]; then
    mudancas="$(git -C "$DESTINO" status --porcelain 2>/dev/null | wc -l | tr -d ' ')"
    if [ -n "$mudancas" ] && [ "$mudancas" != 0 ]; then
      aviso "Atenção: a pasta tem $mudancas arquivo(s) do código modificados ou novos, que não"
      aviso "estão no GitHub. Eles vão ser apagados junto."
    fi
  fi

  if [ -d "$cache" ]; then
    info "Os arquivos que o usp-mcp baixou do e-Disciplinas ficam em $cache."
    perguntar_sn "Apagar esses arquivos baixados também?" n && apagar_cache=1
  fi

  info ""
  info "Vou:"
  if command -v claude >/dev/null 2>&1; then
    info "  - tirar usp-rucard, usp-jupiter e usp-moodle do Claude Code"
  fi
  info "  - apagar $DESTINO, com o programa e o .env (onde fica a sua chave)"
  [ "$apagar_cache" = 1 ] && info "  - apagar $cache"
  if ! perguntar_sn "Confirma a desinstalação?" n; then
    info "Nada foi apagado."
    return 0
  fi

  if command -v claude >/dev/null 2>&1; then
    for s in $SERVIDORES; do
      if claude mcp remove "usp-$s" --scope user >/dev/null 2>&1; then
        ok "usp-$s saiu do Claude Code"
      else
        info "usp-$s não estava registrado no Claude Code"
      fi
    done
  fi

  cd "$HOME" 2>/dev/null || cd /
  rm -rf "$DESTINO" || falha "Não consegui apagar $DESTINO (a mensagem está acima)."
  ok "apaguei $DESTINO"
  if [ "$apagar_cache" = 1 ]; then
    rm -rf "$cache" && ok "apaguei $cache"
  fi

  info ""
  info "A chave continua valendo no e-Disciplinas até vencer. Para cancelá-la agora,"
  info "com o navegador logado: https://edisciplinas.usp.br/user/managetoken.php"
  info "Se o Claude estava aberto, feche e abra para ele esquecer os três servidores."
}

# --------------------------------------------------------------- início

mostrar_ajuda() {
  cat <<AJUDA
Instalador do usp-mcp para Mac e Linux.

Uso:
  bash install.sh                 instala; se já estiver instalado, oferece
                                  atualizar e reparar, ou desinstalar
  bash install.sh --desinstalar   desinstala
  bash install.sh --ajuda         esta mensagem

Pela internet, sem baixar antes:
  curl -fsSL $URL_INSTALADOR | bash

Onde instala: ~/usp-mcp. Para outro lugar: USP_MCP_DIR=/outro/caminho bash install.sh
No Windows o instalador é o install.ps1.
AJUDA
}

principal() {
  local acao=instalar modo
  case "${1:-}" in
    "") ;;
    --desinstalar) acao=desinstalar ;;
    -h|--ajuda|--help) mostrar_ajuda; return 0 ;;
    *) falha "Opção desconhecida: $1" "Use --ajuda para ver as opções." ;;
  esac

  detectar_sistema
  DESTINO="${USP_MCP_DIR:-$HOME/usp-mcp}"
  VENV="$DESTINO/.venv"
  VENV_PY="$VENV/bin/python"

  titulo "usp-mcp — instalador para Mac e Linux"
  info "Projeto não-oficial, sem vínculo com a USP."

  if [ -e "$DESTINO" ] && ! pasta_vazia "$DESTINO"; then
    eh_nosso || falha "Já existe $DESTINO, e não é uma instalação do usp-mcp." \
      "Não vou mexer nela. Mova essa pasta, ou instale em outro lugar:" \
      "  USP_MCP_DIR=/outro/caminho bash install.sh"
    if [ "$acao" = desinstalar ]; then
      desinstalar
      return
    fi
    info ""
    info "O usp-mcp já está instalado em $DESTINO."
    info ""
    info "1) Atualizar e reparar: baixa a versão nova e refaz o que faltar, sem mexer na chave"
    info "2) Desinstalar"
    info "3) Sair sem fazer nada"
    escolher 3
    case "$ESCOLHA" in
      1) modo=reparar ;;
      2) desinstalar; return ;;
      3) info "Nada foi feito."; return 0 ;;
    esac
  else
    if [ "$acao" = desinstalar ]; then
      info "Não há instalação do usp-mcp em $DESTINO. Nada a desinstalar."
      return 0
    fi
    modo=novo
    info ""
    info "Vou instalar o usp-mcp em $DESTINO, em seis passos:"
    info "  1. conferir o Python e o git, e oferecer instalar o que faltar"
    info "  2. baixar o projeto e instalar num ambiente isolado"
    info "  3. conferir os três servidores, sem internet e sem chave"
    info "  4. conectar ao Claude Code"
    info "  5. obter a chave do e-Disciplinas, se você quiser"
    info "  6. conferência final"
    info "Programas do sistema só são instalados se você disser sim. Para desfazer tudo,"
    info "rode o instalador de novo e escolha desinstalar."
    if ! perguntar_sn "Começar?" s; then
      info "Nada foi feito."
      return 0
    fi
  fi

  if eh_wsl; then
    aviso "Você está no WSL, o Linux dentro do Windows. Tudo vai ficar do lado Linux, e só"
    aviso "um assistente rodando aqui dentro vai enxergar. Se o seu Claude é o do Windows,"
    aviso "use o install.ps1, no PowerShell."
    perguntar_sn "Continuar no WSL mesmo assim?" s || { info "Nada foi feito."; return 0; }
  fi

  passo_1_requisitos
  passo_2_instalar "$modo"
  passo_3_conferir
  passo_4_registrar
  passo_5_chave
  passo_6_resumo
}

# A última linha, e a única que executa alguma coisa (ver o cabeçalho).
if [ -t 0 ]; then
  principal "$@"
elif (: </dev/tty) 2>/dev/null; then
  principal "$@" </dev/tty
else
  principal "$@"
fi
