#!/bin/sh
set -eu

if ! command -v svn >/dev/null 2>&1 || ! command -v svnadmin >/dev/null 2>&1; then
    echo "error: install the subversion package first" >&2
    exit 1
fi

base="${1:-$(mktemp -d)}"
repo="$base/repo"
wc="$base/wc"

svnadmin create "$repo"
svn checkout "file://$repo" "$wc" >/dev/null

cd "$wc"
mkdir src
printf 'hello\n' > src/tracked.txt
svn add src src/tracked.txt >/dev/null
svn commit -m 'initial fixture' >/dev/null

printf 'modified\n' >> src/tracked.txt
printf 'new\n' > src/unversioned.txt
printf 'ignored\n' > src/ignored.log
svn propset svn:ignore '*.log' src >/dev/null
svn add src >/dev/null 2>&1 || true

echo "SVN working copy fixture: $wc"
echo "Open it with Nemo, Caja, or Nautilus after installing the extension."
echo
svn status --no-ignore "$wc"
