# Install Go from go.dev into /usr/local/go.
# Argument: a version such as 1.27, a minimum such as >=1.27, or "present".
case $(uname -m) in
  x86_64) arch=amd64 ;;
  aarch64) arch=arm64 ;;
  *) echo "no Go build for $(uname -m)" >&2; exit 1 ;;
esac
if [[ $1 == present || $1 == ">="* ]]; then
  version=$(curl -fsSL 'https://go.dev/VERSION?m=text' | sed -n 1p)
else
  releases=$(curl -fsSL 'https://go.dev/dl/?mode=json&include=all')  # newest first
  version=$(grep -oE "\"version\": *\"go${1//./\\.}(\.[0-9]+)*\"" <<< "$releases" | sed -n '1s/.*"\(go[^"]*\)"/\1/p')
fi
[[ -n $version ]] || { echo "go.dev has no version $1" >&2; exit 1; }

file=$version.linux-$arch.tar.gz
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work" || exit
curl -fsSLO "https://dl.google.com/go/$file"
echo "$(curl -fsSL "https://dl.google.com/go/$file.sha256")  $file" > sums
sha256sum --quiet --check sums
tar -xzf "$file"
sudo rm -rf /usr/local/go
sudo mv go /usr/local/go
sudo chown -R root:root /usr/local/go
for tool in go gofmt; do sudo ln -sfn "/usr/local/go/bin/$tool" "/usr/local/bin/$tool"; done
