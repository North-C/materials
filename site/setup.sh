#!/bin/sh
# macOS, Intel / Apple Silicon. All dependencies stay under site/.
set -eu
cd "$(dirname "$0")"
mkdir -p .local themes
work=$(mktemp -d .local/install.XXXXXX)
trap 'rm -rf "$work"' EXIT
if [ ! -x .local/hugo ]; then
  curl -fLsS https://github.com/gohugoio/hugo/releases/download/v0.173.2/hugo_0.173.2_darwin-universal.pkg -o "$work/hugo.pkg"
  echo "c822d34d40f5bb0c81e47aff7d720d12824a4df3245689312f50be4eb135103a  $work/hugo.pkg" | shasum -a 256 -c -
  pkgutil --expand-full "$work/hugo.pkg" "$work/pkg"
  cp "$work/pkg/Payload/hugo" .local/hugo
fi
if [ ! -d themes/oink ]; then
  curl -fLsS https://codeload.github.com/pgsty/oink/tar.gz/b2a387111d2bf8b5f3a4d42c37cad6adf827d335 -o "$work/oink.tar.gz"
  echo "eddd79e49efbd42641a5fabf9c89929f376be6dcb5fd315908df3e16e7eae348  $work/oink.tar.gz" | shasum -a 256 -c -
  mkdir "$work/oink"
  tar -xzf "$work/oink.tar.gz" --strip-components=1 -C "$work/oink"
  mv "$work/oink" themes/oink
fi
.local/hugo version
