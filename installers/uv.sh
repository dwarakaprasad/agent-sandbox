# Install uv from its GitHub releases. Argument: a full version such as 0.13.4,
# or anything else for the latest release.
case $(uname -m) in
  x86_64 | aarch64) name=uv-$(uname -m)-unknown-linux-gnu ;;
  *) echo "no uv build for $(uname -m)" >&2; exit 1 ;;
esac
releases=https://github.com/astral-sh/uv/releases
if [[ $1 == present || $1 == ">="* ]]; then from=$releases/latest/download; else from=$releases/download/$1; fi
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work" || exit
curl -fsSLO "$from/$name.tar.gz"
curl -fsSL "$from/$name.tar.gz.sha256" > sums
sha256sum --quiet --check sums
tar -xzf "$name.tar.gz"
sudo install -m 755 "$name/uv" "$name/uvx" /usr/local/bin/
