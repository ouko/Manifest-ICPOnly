#!/usr/bin/env bash
set -euo pipefail

export PATH="$HOME/.cargo/bin:$PATH"
export TERM=xterm-256color

dfx start --clean --background
CARGO_INCREMENTAL=0 cargo test --manifest-path src/gate/Cargo.toml
cargo fmt --manifest-path src/gate/Cargo.toml --check
dfx deploy gate --argument "(principal \"$(dfx identity get-principal)\")"

last_seq() {
  dfx canister call gate audit_tail '(1 : nat64)' \
    | PYTHONPATH=anchors python3 -c 'import sys; from anchor_service import parse_dfx_output; entries = parse_dfx_output(sys.stdin.read()); print(entries[-1]["seq"])'
}

assert_seq() {
  local expected=$1
  local actual
  actual=$(last_seq)
  if [[ "$actual" != "$expected" ]]; then
    echo "audit sequence mismatch: expected $expected, got $actual" >&2
    exit 1
  fi
}

assert_unchanged() {
  local expected_head=$1
  local expected_seq=$2
  local current_head
  current_head=$(dfx canister call gate chain_head)
  if [[ "$current_head" != "$expected_head" ]]; then
    echo "audit head changed after rejected update" >&2
    exit 1
  fi
  assert_seq "$expected_seq"
}

assert_seq 1

dfx canister call gate add_principal '(principal "2vxsx-fae", variant { Agent })' >/dev/null
assert_seq 2

dfx canister call gate set_policy '("publish", record { required_approvals = 2 : nat32; min_human_approvals = 2 : nat32; timelock_ns = 0 : nat64; max_payment_e8s_per_day = 1000000000 : nat64 })' >/dev/null
assert_seq 3

proposal=$(dfx canister call --identity anonymous gate propose '(record { kind = variant { PublishPackage = record { registry = "npm"; name = "invariant-check"; version = "1.0.0"; artifact_hash = "abc123"; provenance = null } }; attestation = variant { SelfAsserted }; visibility = variant { Public } })')
[[ "$proposal" == *"(0 : nat64)"* ]]
assert_seq 4
printf 'I1_AGENT_PROPOSE_OK\n'

head=$(dfx canister call gate chain_head)
result=$(dfx canister call --identity anonymous gate approve '(0 : nat64)')
[[ "$result" == *"agents/auditors cannot approve"* ]]
assert_unchanged "$head" 4
result=$(dfx canister call --identity anonymous gate reject '(0 : nat64)')
[[ "$result" == *"cannot reject"* ]]
assert_unchanged "$head" 4

if result=$(dfx canister call --identity anonymous gate add_principal '(principal "aaaaa-aa", variant { Auditor })' 2>&1); then
  echo "agent add_principal unexpectedly succeeded" >&2
  exit 1
fi
[[ "$result" == *"admin only"* ]]
assert_unchanged "$head" 4

if result=$(dfx canister call --identity anonymous gate set_policy '("publish", record { required_approvals = 1 : nat32; min_human_approvals = 0 : nat32; timelock_ns = 0 : nat64; max_payment_e8s_per_day = 0 : nat64 })' 2>&1); then
  echo "agent set_policy unexpectedly succeeded" >&2
  exit 1
fi
[[ "$result" == *"admin only"* ]]
assert_unchanged "$head" 4
printf 'I1_AGENT_APPROVE_REJECT_ADMIN_DENIAL_OK\n'
printf 'I3_FAILED_UPDATES_NO_AUDIT_OK\n'

dfx canister call gate approve '(0 : nat64)' >/dev/null
assert_seq 5
head=$(dfx canister call gate chain_head)
result=$(dfx canister call gate approve '(0 : nat64)')
[[ "$result" == *"already approved"* ]]
assert_unchanged "$head" 5

dfx canister call gate reject '(0 : nat64)' >/dev/null
assert_seq 6
[[ "$(dfx canister call gate pending_proposals)" == *"vec {}"* ]]
[[ "$(dfx canister call gate verify_chain)" == *"(true)"* ]]
printf 'I3_SUCCESS_AND_ERROR_AUDIT_COUNTS_OK\n'
printf 'I6_CLEAN_LIVE_CHAIN_VERIFIED\n'

if grep -RniE 'sign|ecdsa|threshold' src/gate/src/core src/gate/src/lib.rs; then
  echo "unexpected signing reference outside the platform adapter" >&2
  exit 1
fi
if [[ $(grep -c '^fn execute_effect' src/gate/src/platform/icp.rs) -ne 1 ]]; then
  echo "expected exactly one execute_effect signing seam" >&2
  exit 1
fi
printf 'I7_SINGLE_EXECUTE_EFFECT_SIGNING_SEAM_OK\n'
printf 'PHASE1_INVARIANTS_OK\n'
