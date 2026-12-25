# Install Node.js, npm and npx from nodejs.org. Any Node.js that came with the
# image stays in /usr/bin; /usr/local/bin comes first on PATH.
# Argument: a version such as 24 or 24.1, a minimum such as >=22, or "present".
case $(uname -m) in
  x86_64) arch=x64 ;;
  aarch64) arch=arm64 ;;
  *) echo "no Node.js build for $(uname -m)" >&2; exit 1 ;;
esac
index=$(curl -fsSL https://nodejs.org/dist/index.tab)  # newest first
if [[ $1 == present || $1 == ">="* ]]; then
  version=$(awk -F'\t' 'NR > 1 && $10 != "-" && !found { print $1; found = 1 }' <<< "$index")
else
  version=$(awk -F'\t' -v want="v$1." 'NR > 1 && index($1 ".", want) == 1 && !found { print $1; found = 1 }' <<< "$index")
fi
[[ -n $version ]] || { echo "nodejs.org has no version $1" >&2; exit 1; }

name=node-$version-linux-$arch
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work" || exit
curl -fsSLO "https://nodejs.org/dist/$version/$name.tar.gz"
curl -fsSL "https://nodejs.org/dist/$version/SHASUMS256.txt" | grep "  $name.tar.gz\$" > sums
sha256sum --quiet --check sums
tar -xzf "$name.tar.gz"
sudo mkdir -p /opt/sbxctl
sudo rm -rf "/opt/sbxctl/$name"
sudo mv "$name" /opt/sbxctl/
sudo chown -R root:root "/opt/sbxctl/$name"
for tool in node npm npx; do
  sudo ln -sfn "/opt/sbxctl/$name/bin/$tool" "/usr/local/bin/$tool"
done
