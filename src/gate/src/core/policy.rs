use candid::Principal;
use std::collections::HashMap;

use super::model::{ActionKind, Policy, Role, State};

pub(crate) fn policy_for(state: &State, kind: &ActionKind) -> Policy {
    state
        .policies
        .get(kind.kind_tag())
        .cloned()
        .unwrap_or_default()
}

pub(crate) fn satisfied(
    policy: &Policy,
    roles: &HashMap<Principal, Role>,
    approvals: &[Principal],
) -> bool {
    let has_quorum = approvals.len() >= policy.required_approvals as usize;
    let human_approvals = approvals
        .iter()
        .filter(|principal| {
            roles
                .get(*principal)
                .is_some_and(|role| *role != Role::Agent)
        })
        .count();
    has_quorum && human_approvals >= policy.min_human_approvals as usize
}
