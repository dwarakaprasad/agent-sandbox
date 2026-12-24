# Update Claude Code with its own updater. Argument: a full version, or a
# minimum such as >=2.1.358 for the newest release.
if [[ $1 == ">="* ]]; then claude update; else claude install "$1"; fi
