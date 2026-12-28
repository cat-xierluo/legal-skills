#!/bin/bash
# Use the system Bash parser, then exercise only the shim logic on text fixtures.
set -euo pipefail
export LC_ALL=C
script=$(cd "$(dirname "$0")/.." && pwd)/env-doctor.sh
/bin/bash --noprofile --norc -n "$script"

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export HOME="$work"
NVM_HOME="$work/mock nvm [A]"
LOCAL_BIN="$work/shims"

# Never source the full entry point or run other checks.
sed -n -e '/^resolve_nvm_default_bin() {$/,/^}$/p' \
       -e '/^audit_shims() {$/,/^}$/p' \
       -e '/^run_audit() {$/,/^}$/p' "$script" > "$work/functions.sh"
source "$work/functions.sh"
say() { printf '%s\n' "$*"; }
sec() { :; }
audit_path() { :; }
audit_pkg_managers() { :; }
audit_caches() { :; }
audit_shim_list() { :; }
audit_launchagents() { :; }
audit_ledger() { :; }
audit_drift() { :; }

check() {
  local status=0 output
  output=$(run_audit) || status=$?
  if [ "$status" -ne "$1" ] || [[ "$output" != *"$2"* || "$output" == *"$3"* ]]; then
    printf 'FAIL %s (exit %s)\n' "$4" "$status" >&2
    exit 1
  fi
  printf 'ok %s\n' "$4"
}

versions="$NVM_HOME/versions/node"
mkdir -p "$LOCAL_BIN" "$NVM_HOME/alias" "$versions/v20.0.0/bin" "$versions/v22.0.0/bin"
for tool in node npm npx; do
  printf 'fixture\n' > "$versions/v20.0.0/bin/$tool"
  ln -s "$versions/v20.0.0/bin/$tool" "$LOCAL_BIN/$tool"
done
printf '20.0.0\n' > "$NVM_HOME/alias/default"
check 0 '✅ nvm 默认' '半迁移' 'one version, bare default'

printf 'fixture\n' > "$versions/v22.0.0/bin/node"
ln -sf "$versions/v22.0.0/bin/node" "$LOCAL_BIN/node"
printf 'v20.0.0\n' > "$NVM_HOME/alias/default"
check 2 '半迁移）：v20.0.0 v22.0.0' '无法比对' 'two distinct versions, repeated older target'

printf 'lts/absent\n' > "$NVM_HOME/alias/default"
check 3 '半迁移）：v20.0.0 v22.0.0' '✅ nvm 默认' 'split versions with unresolved default'

ln -sf "$versions/v20.0.0/bin/missing" "$LOCAL_BIN/npm"
printf 'outside\n' > "$work/outside"
ln -sf "$work/outside" "$LOCAL_BIN/npx"
check 3 '死链' '半迁移' 'ignore broken and non-nvm links'
