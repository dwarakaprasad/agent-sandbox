# Install a JDK and make it the default. Argument: a major version, or "present".
export DEBIAN_FRONTEND=noninteractive
sudo apt-get update -qq
if [[ $1 == present ]]; then
  package=default-jdk-headless
else
  package=openjdk-$1-jdk-headless
fi
sudo --preserve-env=DEBIAN_FRONTEND apt-get install -y -qq --no-install-recommends "$package"
if [[ $1 != present ]]; then
  for tool in java javac; do
    path=$(update-alternatives --list "$tool" | grep "/java-$1-openjdk" | head -n 1)
    sudo update-alternatives --set "$tool" "$path"
  done
fi
