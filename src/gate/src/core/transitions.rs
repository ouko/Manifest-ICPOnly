use candid::Principal;

use super::model::{
    describe, Action, ActionKind, AttestationTier, Policy, Proposal, PublicationTier, Role, State,
    Status,
};
use super::policy::{policy_for, satisfied};
use super::rail::log_event;

pub(crate) fn initialize(state: &mut State, admin: Principal, ts: u64) {
    state.roles.insert(admin, Role::Admin);
    state.policies.insert(
        "critical".to_string(),
        Policy {
            required_approvals: 3,
            min_human_approvals: 3,
            timelock_ns: 3_600_000_000_000,
            ..Policy::default()
        },
    );
    state
        .policies
        .insert("publish".to_string(), Policy::default());
    log_event(
        state,
        ts,
        admin,
        "gate_initialized".to_string(),
        None,
        AttestationTier::Mandated,
        PublicationTier::Public,
    );
}

pub(crate) fn register_principal(
    state: &mut State,
    caller: Principal,
    principal: Principal,
    role: Role,
    ts: u64,
) {
    assert!(
        matches!(state.roles.get(&caller), Some(Role::Admin)),
        "admin only"
    );
    assert!(
        !(matches!(state.roles.get(&principal), Some(Role::Agent)) && role == Role::Approver),
        "agents cannot be approvers"
    );

    let event = format!("register_principal {principal} as {role:?}");
    state.roles.insert(principal, role);
    log_event(
        state,
        ts,
        caller,
        event,
        None,
        AttestationTier::Mandated,
        PublicationTier::Public,
    );
}

pub(crate) fn update_policy(
    state: &mut State,
    caller: Principal,
    tag: &str,
    policy: Policy,
    ts: u64,
) {
    assert!(
        matches!(state.roles.get(&caller), Some(Role::Admin)),
        "admin only"
    );

    let event = format!(
        "set_policy {tag} -> quorum {} (human {}) timelock {}ns",
        policy.required_approvals, policy.min_human_approvals, policy.timelock_ns
    );
    state.policies.insert(tag.to_string(), policy);
    log_event(
        state,
        ts,
        caller,
        event,
        None,
        AttestationTier::Mandated,
        PublicationTier::Public,
    );
}

pub(crate) fn submit_proposal(
    state: &mut State,
    requester: Principal,
    action: Action,
    ts: u64,
) -> u64 {
    assert!(
        state.roles.contains_key(&requester),
        "unregistered principal"
    );

    let policy = policy_for(state, &action.kind);
    let id = state.next_id;
    state.next_id += 1;
    let event = format!("propose #{id}: {}", describe(&action.kind));
    let attestation = action.attestation.clone();
    let visibility = action.visibility.clone();
    let proposal = Proposal {
        id,
        action,
        requester,
        approvals: Vec::new(),
        status: Status::Pending,
        created_at: ts,
        execute_after: ts + policy.timelock_ns,
    };
    state.proposals.insert(id, proposal);
    log_event(
        state,
        ts,
        requester,
        event,
        Some(id),
        attestation,
        visibility,
    );
    id
}

pub(crate) fn approve_proposal(
    state: &mut State,
    caller: Principal,
    id: u64,
    ts: u64,
) -> Result<(), String> {
    if !matches!(state.roles.get(&caller), Some(Role::Admin | Role::Approver)) {
        return Err("agents/auditors cannot approve".to_string());
    }
    let policy = match state.proposals.get(&id) {
        Some(proposal) => policy_for(state, &proposal.action.kind),
        None => return Err("proposal not found".to_string()),
    };

    let State {
        proposals, roles, ..
    } = state;
    let proposal = proposals
        .get_mut(&id)
        .ok_or_else(|| "proposal not found".to_string())?;
    if proposal.status != Status::Pending {
        return Err("proposal not pending".to_string());
    }
    if proposal.approvals.contains(&caller) {
        return Err("already approved".to_string());
    }

    proposal.approvals.push(caller);
    if satisfied(&policy, roles, &proposal.approvals) {
        proposal.status = Status::Approved;
    }
    let status = proposal.status.clone();
    let attestation = proposal.action.attestation.clone();
    let visibility = proposal.action.visibility.clone();
    let event = format!("approve #{id} -> {status:?}");
    log_event(state, ts, caller, event, Some(id), attestation, visibility);
    Ok(())
}

pub(crate) fn reject_proposal(
    state: &mut State,
    caller: Principal,
    id: u64,
    ts: u64,
) -> Result<(), String> {
    if !matches!(state.roles.get(&caller), Some(Role::Admin | Role::Approver)) {
        return Err("cannot reject".to_string());
    }

    let proposal = state
        .proposals
        .get_mut(&id)
        .ok_or_else(|| "proposal not found".to_string())?;
    if proposal.status != Status::Pending {
        return Err("proposal not pending".to_string());
    }
    proposal.status = Status::Rejected;
    let attestation = proposal.action.attestation.clone();
    let visibility = proposal.action.visibility.clone();
    log_event(
        state,
        ts,
        caller,
        format!("reject #{id}"),
        Some(id),
        attestation,
        visibility,
    );
    Ok(())
}

pub(crate) fn execute_proposal(
    state: &mut State,
    caller: Principal,
    effect: fn(&Action) -> String,
    id: u64,
    ts: u64,
) -> Result<String, String> {
    let policy = match state.proposals.get(&id) {
        Some(proposal) => policy_for(state, &proposal.action.kind),
        None => return Err("proposal not found".to_string()),
    };
    let State {
        proposals,
        roles,
        spend_day,
        spend_today_e8s,
        ..
    } = state;
    let proposal = proposals
        .get_mut(&id)
        .ok_or_else(|| "proposal not found".to_string())?;

    if proposal.status != Status::Approved {
        return Err("proposal not approved".to_string());
    }
    if !satisfied(&policy, roles, &proposal.approvals) {
        return Err("quorum no longer satisfied".to_string());
    }
    if ts < proposal.execute_after {
        let seconds_remaining = (proposal.execute_after - ts).div_ceil(1_000_000_000);
        return Err(format!(
            "time-locked: {seconds_remaining} seconds remaining"
        ));
    }

    let payment = match &proposal.action.kind {
        ActionKind::Payment { amount_e8s, .. } => {
            let day = ts / 86_400_000_000_000;
            let current_spend = if *spend_day == day {
                *spend_today_e8s
            } else {
                0
            };
            if current_spend.saturating_add(*amount_e8s) > policy.max_payment_e8s_per_day {
                return Err("daily payment velocity limit exceeded".to_string());
            }
            Some((day, current_spend, *amount_e8s))
        }
        _ => None,
    };

    let effect = effect(&proposal.action);
    proposal.status = Status::Executed;
    if let Some((day, current_spend, amount_e8s)) = payment {
        *spend_day = day;
        *spend_today_e8s = current_spend + amount_e8s;
    }
    let attestation = proposal.action.attestation.clone();
    let visibility = proposal.action.visibility.clone();
    log_event(
        state,
        ts,
        caller,
        format!("execute #{id}: {effect}"),
        Some(id),
        attestation,
        visibility,
    );
    Ok(effect)
}
