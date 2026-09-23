#!/usr/bin/env bash
# Fake-Orca integration for Wave task preparation, pre-created Task reuse and PM rebinding.
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
WAVE="$SCRIPT_DIR/orca-wave-prepare.sh"
REGISTER="$SCRIPT_DIR/orca-supervised-register.sh"
PM="$SCRIPT_DIR/pm-orchestrate.sh"
TMP_ROOT=$(mktemp -d)
trap 'rm -rf "$TMP_ROOT"' EXIT

pass=0
fail=0
ok() { echo "  ✓ $1"; pass=$((pass + 1)); }
bad() { echo "  ✗ $1" >&2; fail=$((fail + 1)); }

FAKE="$TMP_ROOT/fake-orca"
export FAKE_ORCA_LOG="$TMP_ROOT/orca.log"
export FAKE_ORCA_STATE="$TMP_ROOT/orca-state"
export FAKE_WAVE_ROOT="$TMP_ROOT"
: > "$FAKE_ORCA_LOG"
: > "$FAKE_ORCA_STATE"

cat > "$FAKE" <<'FAKE'
#!/usr/bin/env bash
set -euo pipefail
{
  for arg in "$@"; do printf '%q ' "$arg"; done
  printf '\n'
} >> "$FAKE_ORCA_LOG"
case "$1 $2" in
  "status --json")
    echo '{"ok":true,"result":{"runtime":{"reachable":true,"runtimeId":"runtime-wave"}}}'
    ;;
  "orchestration run-create")
    echo '{"ok":true,"result":{"run":{"id":"run-wave","coordinator_handle":"term-pm"}},"_meta":{"runtimeId":"runtime-wave"}}'
    ;;
  "orchestration run-use"|"orchestration run-current")
    sender=""
    while [ "$#" -gt 0 ]; do
      if [ "$1" = --from ]; then sender="$2"; break; fi
      shift
    done
    jq -cn --arg sender "$sender" '{ok:true,result:{run:{id:"run-wave",coordinator_handle:$sender}},_meta:{runtimeId:"runtime-wave"}}'
    ;;
  "terminal show")
    jq -cn --arg sender "$4" '{ok:true,result:{terminal:{handle:$sender,connected:true,writable:true,orphaned:false,exitCause:null}},_meta:{runtimeId:"runtime-wave"}}'
    ;;
  "orchestration task-create")
    count=$(wc -l < "$FAKE_ORCA_STATE" | tr -d ' ')
    count=$((count + 1))
    printf '%s\n' "$count" >> "$FAKE_ORCA_STATE"
    printf '{"ok":true,"result":{"task":{"id":"task-%s"}}}\n' "$count"
    ;;
  "orchestration worker-start")
    task=""
    while [ "$#" -gt 0 ]; do
      if [ "$1" = "--task" ]; then task="$2"; break; fi
      shift
    done
    printf '{"ok":true,"result":{"dispatch":{"id":"ctx-%s"}}}\n' "$task"
    ;;
  "worktree show")
    id=${4#id:}
    name=${id##*/}
    jq -n --arg id "$id" --arg path "$FAKE_WAVE_ROOT/$name" '{ok:true,result:{worktree:{id:$id,path:$path}}}'
    ;;
  "orchestration dispatch-show")
    task=$4
    case "$task" in task-1) name=api ;; task-2) name=ui ;; *) exit 64 ;; esac
    jq -n --arg task "$task" --arg terminal "term-$name" \
      '{ok:true,_meta:{runtimeId:"runtime-fixture"},result:{dispatch:{id:("ctx-"+$task),task_id:$task,
        assignee_handle:$terminal,run_id:"run-wave",process_incarnation:"process-fixture",
        capability_hash:("a"*64)}}}'
    ;;
  "orchestration check")
    ack=""
    while [ "$#" -gt 0 ]; do
      if [ "$1" = --ack ]; then ack="$2"; break; fi
      shift
    done
    if [ -n "$ack" ]; then
      jq -cn --arg ack "$ack" '{ok:true,result:{runId:"run-wave",count:0,messages:[],acknowledged:$ack}}'
    else
      echo '{"ok":true,"result":{"runId":"run-wave","deliveryId":null,"count":0,"messages":[]}}'
    fi
    ;;
  *)
    echo '{"ok":true,"result":{}}'
    ;;
esac
FAKE
chmod +x "$FAKE"
export ORCA_CLI_COMMAND="$FAKE"

MANIFEST="$TMP_ROOT/wave.json"
cat > "$MANIFEST" <<'JSON'
{
  "objective": "harden lifecycle",
  "tasks": [
    {"key": "api", "title": "API", "spec": "Change API only; run API tests."},
    {"key": "ui", "title": "UI", "spec": "Change UI only; run UI tests."}
  ]
}
JSON

echo "Case 1: Wave creates one Run and every Task before worker start"
RECEIPT="$TMP_ROOT/wave-receipt.json"
bash "$WAVE" --manifest "$MANIFEST" --from term-pm --receipt "$RECEIPT" > "$TMP_ROOT/wave.out"
if jq -e '.run_id == "run-wave" and (.tasks | length == 2) and .tasks[0].task_id == "task-1" and .tasks[1].task_id == "task-2"' "$RECEIPT" >/dev/null; then
  ok "Wave receipt contains one Run and two Tasks"
else
  bad "Wave receipt is incomplete"
fi
[ "$(grep -c '^orchestration run-create ' "$FAKE_ORCA_LOG")" -eq 1 ] && ok "run-create called once" || bad "run-create was not called exactly once"
[ "$(grep -c '^orchestration task-create ' "$FAKE_ORCA_LOG")" -eq 2 ] && ok "both Tasks pre-created" || bad "expected two task-create calls"
prefixed_spec=$(bash -c 'source "$1"; orca_supervised_task_spec "BUSINESS SPEC"' _ "$SCRIPT_DIR/orca-supervised-protocol.sh")
if [[ "$prefixed_spec" == SUPERVISED\ COMPLETION\ PROTOCOL* ]] \
  && [[ "$prefixed_spec" == *$'\n\nBUSINESS SPEC' ]] \
  && grep -q 'SUPERVISED.*COMPLETION.*PROTOCOL' "$FAKE_ORCA_LOG"; then
  ok "worker_done reminder is the first Task-spec paragraph"
else
  bad "Task-spec completion reminder missing or misplaced"
fi
probe_command=$(bash -c 'source "$1"; orca_supervised_session_context_probe_command' _ "$SCRIPT_DIR/orca-supervised-protocol.sh")
probe_line_count=$(printf '%s\n' "$probe_command" | awk 'END {print NR}')
if [ "$probe_line_count" -eq 1 ] \
  && [[ "$prefixed_spec" == *$'```bash\n'"$probe_command"$'\n```'* ]]; then
  ok "Session Context probe is one canonical single-line Task command"
else
  bad "Session Context probe drifted from the Task command"
fi
if [[ "$probe_command" != *'*'* ]]; then
  ok "Session Context probe is wildcard-free for exact Claude permissions"
else
  bad "Session Context probe contains a wildcard that broadens or blocks Claude permissions"
fi
probe_context="$TMP_ROOT/probe-context"
mkdir -p "$probe_context"
if probe_output=$(WORKER_SESSION_CONTEXT="$probe_context" \
    SCOPE_GUARD_SESSION_ROOT="$probe_context" \
    WORKER_INSTALL_AUTH_FILE="$probe_context/INSTALL_AUTHORIZATION.json" \
    bash -c "$probe_command") \
  && [ "$(printf '%s\n' "$probe_output" | sed -n '1p')" = "$probe_context" ] \
  && [ "$(printf '%s\n' "$probe_output" | sed -n '2p')" = "$probe_context/." ]; then
  ok "wildcard-free Session Context probe validates matching absolute bindings"
else
  printf 'probe output:\n%s\n' "$probe_output" >&2
  bad "wildcard-free Session Context probe failed matching absolute bindings"
fi
exact_protocol_commands=$(bash -c 'source "$1"; orca_supervised_protocol_exact_shell_commands exact_only 1 ""' _ "$SCRIPT_DIR/orca-supervised-protocol.sh")
precreated_protocol_commands=$(bash -c 'source "$1"; orca_supervised_protocol_exact_shell_commands exact_only 0 task-precreated' _ "$SCRIPT_DIR/orca-supervised-protocol.sh")
default_protocol_commands=$(bash -c 'source "$1"; orca_supervised_protocol_exact_shell_commands safe_lifecycle_plus_exact 1 task-precreated' _ "$SCRIPT_DIR/orca-supervised-protocol.sh")
plain_exact_protocol_commands=$(bash -c 'source "$1"; orca_supervised_protocol_exact_shell_commands exact_only 0 ""' _ "$SCRIPT_DIR/orca-supervised-protocol.sh")
if [ "$exact_protocol_commands" = "$probe_command" ] \
  && [ "$precreated_protocol_commands" = "$probe_command" ] \
  && [ -z "$default_protocol_commands" ] \
  && [ -z "$plain_exact_protocol_commands" ] \
  && grep -Fq 'orca_supervised_protocol_exact_shell_commands' "$SCRIPT_DIR/spawn-worker.sh"; then
  ok "only supervised exact-only authority automatically receives the canonical probe"
else
  bad "supervised exact-only authority does not match the canonical probe boundary"
fi

echo "Case 2: pre-created Tasks are reused without task-create races"
mkdir -p "$TMP_ROOT/agent-authority"
for name in api ui; do
  mkdir -p "$TMP_ROOT/$name/.claude/agent-sessions/wave"
  printf '%s\n' '{"schema":"multi-agent-orchestration.authority-receipt.v1"}' > "$TMP_ROOT/agent-authority/$name.json"
  jq -n --arg authority "$TMP_ROOT/agent-authority/$name.json" --arg terminal "term-$name" --arg wt "repo::/tmp/$name" \
    '{session:{orca:{terminal_handle:$terminal,worktree_id:$wt}},execution_authority:{authority_receipt_file:$authority}}' \
    > "$TMP_ROOT/$name/.claude/agent-sessions/wave/METADATA.json"
done
bash "$REGISTER" --worktree-id 'repo::/tmp/api' --terminal-handle term-api \
  --authority-receipt "$TMP_ROOT/agent-authority/api.json" \
  --run-id run-wave --coordinator-handle term-pm --task-id task-1 > "$TMP_ROOT/register-api.out"
bash "$REGISTER" --worktree-id 'repo::/tmp/ui' --terminal-handle term-ui \
  --authority-receipt "$TMP_ROOT/agent-authority/ui.json" \
  --run-id run-wave --coordinator-handle term-pm --task-id task-2 > "$TMP_ROOT/register-ui.out"
[ "$(grep -c '^orchestration task-create ' "$FAKE_ORCA_LOG")" -eq 2 ] && ok "register reused Tasks without creating more" || bad "register created a Task during worker start"
[ "$(grep -c '^orchestration worker-start ' "$FAKE_ORCA_LOG")" -eq 2 ] && ok "both workers started from pre-created Tasks" || bad "expected two worker-start calls"
if ! grep -q '^orchestration run-use ' "$FAKE_ORCA_LOG"; then
  ok "parallel registration reuses the receipt handle without run-use rebinding"
else
  bad "pre-created Task registration unexpectedly rebound the Run"
fi

echo "Case 3: PM wait rebinds the Run before consuming Delivery"
REPO="$TMP_ROOT/repo"
WT="$TMP_ROOT/pm-worker"
SESSION=pm-rebind
mkdir -p "$REPO"
git -C "$REPO" init -q
printf '%s\n' base > "$REPO/base.txt"
git -C "$REPO" add base.txt
GIT_AUTHOR_NAME=Test GIT_AUTHOR_EMAIL=test@example.invalid \
  GIT_COMMITTER_NAME=Test GIT_COMMITTER_EMAIL=test@example.invalid \
  git -C "$REPO" commit -q -m base
git -C "$REPO" worktree add -q -b test-pm-rebind "$WT"
mkdir -p "$WT/.claude/agent-sessions/$SESSION"
jq -n --arg project "$REPO" --arg worktree "$WT" --arg session "$SESSION" \
  '{project:$project,worktree:$worktree,session:{id:$session,orca:{runtime_id:"runtime-wave",worktree_id:"repo::worker",terminal_handle:"term-worker",supervised:{run_id:"run-wave",coordinator_handle:"term-old",task_id:"task-1",dispatch_id:"ctx-task-1"}}},runtime:{provider_lease:{file:""}}}' \
  > "$WT/.claude/agent-sessions/$SESSION/METADATA.json"
: > "$FAKE_ORCA_LOG"
bash "$PM" wait --worktree "$WT" --session "$SESSION" --from term-pm-rebound --timeout 1 > "$TMP_ROOT/wait.out"
control_calls=$(grep '^orchestration ' "$FAKE_ORCA_LOG")
first_call=$(printf '%s\n' "$control_calls" | sed -n '1p')
second_call=$(printf '%s\n' "$control_calls" | sed -n '2p')
last_call=$(printf '%s\n' "$control_calls" | tail -1)
[[ "$first_call" == *'run-use --id run-wave --from term-pm-rebound'* ]] && [[ "$second_call" == *'run-current --from term-pm-rebound'* ]] && ok "explicit run-use is verified with run-current before check" || bad "PM binding was not read back"
[[ "$last_call" == orchestration\ check* ]] && [[ "$last_call" == *'--terminal term-pm-rebound'* ]] && [[ "$last_call" != *'--run'* ]] && ok "check consumes the exact sender's bound Run" || bad "check did not use rebound coordinator"
[ "$(jq -r '.session.orca.supervised.coordinator_handle' "$WT/.claude/agent-sessions/$SESSION/METADATA.json")" = "term-pm-rebound" ] && ok "rebound coordinator handle persisted" || bad "METADATA coordinator handle was not refreshed"

echo ""
echo "Result: $pass pass, $fail fail"
[ "$fail" -eq 0 ]
