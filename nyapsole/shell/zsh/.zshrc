# Nyapsole shell integration for zsh. ZDOTDIR points here.
if [ -f "$HOME/.zshenv" ]; then
  source "$HOME/.zshenv"
fi
if [ -f "$HOME/.zshrc" ]; then
  source "$HOME/.zshrc"
fi

__nyapsole_precmd() {
  local code=$?
  printf '\033]133;D;%s\007' "$code"
  printf '\033]7;file://%s%s\007' "${HOST:-localhost}" "$PWD"
}
precmd_functions+=(__nyapsole_precmd)
