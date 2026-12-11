#!/bin/bash
# Release mort and point the Homebrew tap at it, so `brew upgrade mort` gets the new version.
# Usage: packaging/release.sh 0.4.1   (run from the repository root, on main, with gh logged in)
# Before running: set the version in mort/__init__.py and the README badge, and note it in docs/LOG.md.
set -euo pipefail

version="${1:?usage: packaging/release.sh VERSION}"
tag="v$version"
repo="mesubash/mort"
tap="mesubash/homebrew-tap"

[ "$(git branch --show-current)" = main ] || { echo "release from main"; exit 1; }
[ -z "$(git status --porcelain)" ] || { echo "commit or stash changes first"; exit 1; }
grep -q "__version__ = \"$version\"" mort/__init__.py || { echo "mort/__init__.py is not $version"; exit 1; }
grep -q "version-$version-" README.md || { echo "README badge is not $version"; exit 1; }
python3 -m unittest discover -s tests -q

git push origin main
git tag "$tag"
git push origin "$tag"
gh release create "$tag" -R "$repo" --title "mort $version" --generate-notes

url="https://github.com/$repo/archive/refs/tags/$tag.tar.gz"
sha=$(curl -sSfL "$url" | shasum -a 256 | cut -d' ' -f1)

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
gh repo clone "$tap" "$work/tap" -- -q
sed -e "s|refs/tags/v[0-9.]*\.tar\.gz|refs/tags/$tag.tar.gz|" \
    -e "s|sha256 \".*\"|sha256 \"$sha\"|" packaging/mort.rb > "$work/tap/Formula/mort.rb"
git -C "$work/tap" add Formula/mort.rb
git -C "$work/tap" commit -qm "mort $version"
git -C "$work/tap" push -q origin HEAD

brew update --quiet
if brew list mort >/dev/null 2>&1; then brew upgrade mort || true; else brew install "${tap%/homebrew-tap}/tap/mort"; fi
brew test mort
mort --version
echo "released $tag; tap points at $url"
