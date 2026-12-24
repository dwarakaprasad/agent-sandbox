# Install Ubuntu or Debian packages. Arguments: package names.
export DEBIAN_FRONTEND=noninteractive
sudo apt-get update -qq
sudo --preserve-env=DEBIAN_FRONTEND apt-get install -y -qq --no-install-recommends "$@"
