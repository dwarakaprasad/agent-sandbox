"""Give every way into the sandbox the same shell and environment.

The kit already loads one environment file for Bash, SSH logins and Claude Code.
sbxctl keeps a marked block in that file and in Zsh's own files; anything
outside the block belongs to the user and is kept.
"""

import shlex

from .. import lifecycle, sbx
from ..log import info

ENVIRONMENT = "/etc/sandbox-persistent.sh"

# Many clients refuse to start without a key. sbx puts the real one into requests.
_PLACEHOLDERS = {
    "google": ["GEMINI_API_KEY", "GOOGLE_API_KEY"],
    "openai": ["OPENAI_API_KEY"],
    "openrouter": ["OPENROUTER_API_KEY"],
}

_FUNCTIONS = r"""
set -euo pipefail
changed=
# Replace the marked block of a file with standard input, if it differs.
block() {
  local file=$1 begin='# >>> sbxctl >>>' end='# <<< sbxctl <<<' old new
  old=$( [[ ! -f $file ]] || cat "$file"; echo x )
  new=$(
    [[ ! -f $file ]] || awk -v b="$begin" -v e="$end" '$0 == b { skip = 1 } !skip { print } $0 == e { skip = 0 }' "$file"
    echo "$begin"; cat; echo "$end"; echo x
  )
  [[ $old != "$new" ]] || return 0
  changed+=" $file"
  [[ -n $check_only ]] || printf %s "${new%x}" > "$file"
}
"""

_ENVIRONMENT = r"""
java_home=
if javac=$(command -v javac); then java_home=$(dirname "$(dirname "$(readlink -f "$javac")")"); fi
{
  # The image sets no language; without UTF-8, themes with symbols print errors.
  echo 'export LANG="${LANG:-C.UTF-8}"'
  [[ -z $java_home ]] || echo "export JAVA_HOME='$java_home'"
  echo 'case ":$PATH:" in *":$HOME/go/bin:"*) ;; *) export PATH="$PATH:$HOME/go/bin" ;; esac'
  for variable in $placeholders; do echo "export $variable=proxy-managed"; done
} | { cat > "$work"; }
block /etc/sandbox-persistent.sh < "$work"
"""

_ZSH = r"""
zsh=$(command -v zsh) || { echo "zsh is not installed" >&2; exit 1; }
omz=$HOME/.oh-my-zsh
[[ -r $omz/oh-my-zsh.sh ]] || { echo "Oh My Zsh is not installed" >&2; exit 1; }
if [[ ! -e $omz/themes/$theme.zsh-theme && ! -e $omz/custom/themes/$theme.zsh-theme ]]; then
  echo "Oh My Zsh has no theme named $theme" >&2; exit 1
fi
for plugin in $plugins; do
  if [[ ! -d $omz/plugins/$plugin && ! -d $omz/custom/plugins/$plugin ]]; then
    echo "Oh My Zsh has no plugin named $plugin" >&2; exit 1
  fi
done
# Every Zsh reads .zshenv, including those that run a single command.
block "$HOME/.zshenv" <<'EOF'
[ -r /etc/sandbox-persistent.sh ] && . /etc/sandbox-persistent.sh
EOF
block "$HOME/.zshrc" <<EOF
export ZSH="\$HOME/.oh-my-zsh"
ZSH_THEME="$theme"
plugins=($plugins)
zstyle ':omz:update' mode disabled
source "\$ZSH/oh-my-zsh.sh"
EOF
# The SSH service in sbx always starts Bash, whatever the account's shell is.
# It sets no SSH variables either, so this recognises a top-level interactive
# login. Running bash inside a session, or sbx exec -it NAME bash, gives Bash.
block "$HOME/.profile" <<EOF
case \$- in *i*)
  if [ "\$SHLVL" = 1 ] && [ -x "$zsh" ]; then
    export SHELL="$zsh"
    exec "$zsh" -l
  fi ;;
esac
EOF
if [[ $(getent passwd "$(id -un)" | cut -d: -f7) != "$zsh" ]]; then
  changed+=" login shell"
  [[ -n $check_only ]] || sudo chsh -s "$zsh" "$(id -un)"
fi
"""


def _run(profile, check_only):
    name, settings = lifecycle.name_of(profile), profile.get("shell")
    placeholders = [v for service in sorted(profile.get("identities", {})) for v in _PLACEHOLDERS.get(service, [])]
    values = {"check_only": "1" if check_only else "", "placeholders": " ".join(placeholders)}
    if settings is not None:
        values |= {"theme": settings.get("theme", "robbyrussell"), "plugins": " ".join(settings.get("plugins", []))}
    script = "".join(f"{key}={shlex.quote(value)}\n" for key, value in values.items())
    script += _FUNCTIONS + "work=$(mktemp)\ntrap 'rm -f \"$work\"' EXIT\n" + _ENVIRONMENT
    if settings is not None:
        script += _ZSH
    return sbx.run_script(name, script + '\necho "changed:$changed"\n', timeout=120).strip().removeprefix("changed:").strip()


def gaps(profile):
    try:
        changed = _run(profile, check_only=True)
    except sbx.SbxError:
        return ["configure the shell, once its tools are installed"]
    return [f"configure the shell: {changed}"] if changed else []


def apply(profile):
    changed = _run(profile, check_only=False)
    info(f"{lifecycle.name_of(profile)}: shell " + (f"configured: {changed}" if changed else "already configured"))
