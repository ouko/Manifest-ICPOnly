mod core;
mod platform;

use candid::Principal;
use core::model::{Action, AuditEntry, Policy, Proposal, Role};
#[cfg(test)]
use core::model::{ActionKind, AttestationTier, PublicationTier, Status};
use platform::icp::{init, query, update, HttpRequest, HttpResponse};

#[init]
fn init(admin: Principal) {
    platform::icp::initialize(admin);
}

#[update]
fn add_principal(principal: Principal, role: Role) {
    platform::icp::add_principal(principal, role);
}

#[update]
fn set_policy(tag: String, policy: Policy) {
    platform::icp::set_policy(tag, policy);
}

#[update]
fn propose(action: Action) -> u64 {
    platform::icp::propose(action)
}

#[update]
fn approve(id: u64) -> Result<(), String> {
    platform::icp::approve(id)
}

#[update]
fn reject(id: u64) -> Result<(), String> {
    platform::icp::reject(id)
}

#[update]
fn execute(id: u64) -> Result<String, String> {
    platform::icp::execute(id)
}

#[query]
fn chain_head() -> String {
    platform::icp::chain_head()
}

#[query]
fn audit_tail(n: u64) -> Vec<AuditEntry> {
    platform::icp::audit_tail(n)
}

#[query]
fn verify_chain() -> bool {
    platform::icp::verify_chain()
}

#[query]
fn pending_proposals() -> Vec<Proposal> {
    platform::icp::pending_proposals()
}

#[query]
fn http_request(_request: HttpRequest) -> HttpResponse {
    platform::icp::dashboard_response()
}

#[query]
fn ping() -> String {
    "gate alive".to_string()
}

#[cfg(test)]
#[allow(dead_code)]
#[candid::candid_method(query, rename = "__export_model")]
fn export_model_types(
    _role: Role,
    _attestation: AttestationTier,
    _publication: PublicationTier,
    _action_kind: ActionKind,
    _action: Action,
    _policy: Policy,
    _proposal: Proposal,
    _audit_entry: AuditEntry,
    _status: Status,
) {
}

candid::export_service!();

#[cfg(test)]
fn candid_interface() -> String {
    let did = __export_service();
    let Some(method_start) = did.find("__export_model :") else {
        return did;
    };
    let start = did[..method_start].rfind('\n').map_or(0, |index| index + 1);
    let Some(relative_end) = did[method_start..].find(';') else {
        return did;
    };
    let method_end = method_start + relative_end + 1;
    let end = did[method_end..]
        .find('\n')
        .map_or(method_end, |index| method_end + index + 1);
    format!("{}{}", &did[..start], &did[end..])
}

#[cfg(test)]
#[test]
fn export_candid() {
    std::fs::write(
        concat!(env!("CARGO_MANIFEST_DIR"), "/gate.did"),
        candid_interface(),
    )
    .unwrap();
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::core::model::State;
    use crate::core::policy::{policy_for, satisfied};
    use crate::core::rail::{audit_tail, chain_head, log_event, verify_chain};
    use crate::core::transitions::*;

    fn test_effect(action: &Action) -> String {
        format!(
            "EFFECT [{:?}] attestation={:?} visibility={:?}",
            action.kind, action.attestation, action.visibility
        )
    }

    fn action_kinds() -> Vec<ActionKind> {
        vec![
            ActionKind::Payment {
                to: Principal::anonymous(),
                amount_e8s: 0,
                memo: String::new(),
            },
            ActionKind::PublishPackage {
                registry: String::new(),
                name: String::new(),
                version: String::new(),
                artifact_hash: String::new(),
                provenance: None,
            },
            ActionKind::DataExport {
                dataset: String::new(),
                bytes: 0,
                destination: String::new(),
            },
            ActionKind::ConfigChange {
                target: String::new(),
                description: String::new(),
            },
            ActionKind::DestructiveOp {
                target: String::new(),
                description: String::new(),
            },
            ActionKind::IncidentReport {
                severity: String::new(),
                summary: String::new(),
                details_uri: String::new(),
            },
            ActionKind::Custom {
                kind: String::new(),
                payload: String::new(),
            },
        ]
    }

    #[test]
    fn policy_defaults_match_the_contract() {
        let policy = Policy::default();

        assert_eq!(policy.required_approvals, 2);
        assert_eq!(policy.min_human_approvals, 2);
        assert_eq!(policy.timelock_ns, 0);
        assert_eq!(policy.max_payment_e8s_per_day, 1_000_000_000);
    }

    #[test]
    fn action_kinds_map_to_their_policy_tags() {
        let tags: Vec<&str> = action_kinds().iter().map(ActionKind::kind_tag).collect();

        assert_eq!(
            tags,
            vec!["payment", "publish", "export", "critical", "critical", "incident", "custom"]
        );
    }

    #[test]
    fn initialization_seeds_policies_and_the_genesis_audit_entry() {
        let admin = Principal::anonymous();
        let mut state = State::default();

        initialize(&mut state, admin, 42);

        assert_eq!(state.roles.get(&admin), Some(&Role::Admin));
        assert_eq!(
            state.policies.get("critical"),
            Some(&Policy {
                required_approvals: 3,
                min_human_approvals: 3,
                timelock_ns: 3_600_000_000_000,
                ..Policy::default()
            })
        );
        assert_eq!(state.policies.get("publish"), Some(&Policy::default()));

        assert_eq!(state.audit.len(), 1);
        let genesis = &state.audit[0];
        assert_eq!(genesis.seq, 1);
        assert_eq!(genesis.ts, 42);
        assert_eq!(genesis.actor, admin);
        assert_eq!(genesis.event, "gate_initialized");
        assert_eq!(genesis.proposal_id, None);
        assert_eq!(genesis.attestation, AttestationTier::Mandated);
        assert_eq!(genesis.visibility, PublicationTier::Public);
        assert_eq!(genesis.substrate, "icp");
        assert_eq!(genesis.prev_hash, "GENESIS");
        assert_eq!(
            genesis.hash,
            "70ea4a941b83a2d39700f88a897672412ca715030ae2d4d4a5828be7d2da6c43"
        );

        let encoded = candid::encode_one(genesis).unwrap();
        let decoded: AuditEntry = candid::decode_one(&encoded).unwrap();
        assert_eq!(&decoded, genesis);
        assert_eq!(decoded.substrate, "icp");
    }

    fn publish_action() -> Action {
        Action {
            kind: ActionKind::PublishPackage {
                registry: "npm".to_string(),
                name: "manifest-demo".to_string(),
                version: "1.0.0".to_string(),
                artifact_hash: "abc123".to_string(),
                provenance: None,
            },
            attestation: AttestationTier::SelfAsserted,
            visibility: PublicationTier::Public,
        }
    }

    #[test]
    fn admin_principal_and_policy_updates_are_audited() {
        let admin = Principal::anonymous();
        let agent = Principal::from_text("aaaaa-aa").unwrap();
        let mut state = State::default();
        initialize(&mut state, admin, 42);

        register_principal(&mut state, admin, agent, Role::Agent, 100);

        assert_eq!(state.roles.get(&agent), Some(&Role::Agent));
        assert_eq!(state.audit.len(), 2);
        assert_eq!(
            state.audit.last().unwrap().event,
            "register_principal aaaaa-aa as Agent"
        );

        let policy = Policy {
            required_approvals: 4,
            min_human_approvals: 3,
            timelock_ns: 50,
            max_payment_e8s_per_day: 123,
        };
        update_policy(&mut state, admin, "publish", policy.clone(), 101);

        assert_eq!(state.policies.get("publish"), Some(&policy));
        assert_eq!(state.audit.len(), 3);
        assert_eq!(
            state.audit.last().unwrap().event,
            "set_policy publish -> quorum 4 (human 3) timelock 50ns"
        );
    }

    #[test]
    fn non_admin_updates_fail_without_mutation_or_audit() {
        let admin = Principal::anonymous();
        let outsider = Principal::from_text("aaaaa-aa").unwrap();
        let mut state = State::default();
        initialize(&mut state, admin, 42);

        let registration = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            register_principal(&mut state, outsider, admin, Role::Auditor, 100);
        }));
        assert!(registration.is_err());
        assert!(!state.roles.contains_key(&outsider));
        assert_eq!(state.audit.len(), 1);

        let policy_update = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            update_policy(&mut state, outsider, "publish", Policy::default(), 100);
        }));
        assert!(policy_update.is_err());
        assert_eq!(state.policies.get("publish"), Some(&Policy::default()));
        assert_eq!(state.audit.len(), 1);
    }

    #[test]
    fn an_agent_cannot_be_promoted_to_approver() {
        let admin = Principal::anonymous();
        let agent = Principal::from_text("aaaaa-aa").unwrap();
        let mut state = State::default();
        initialize(&mut state, admin, 42);
        register_principal(&mut state, admin, agent, Role::Agent, 100);

        let promotion = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            register_principal(&mut state, admin, agent, Role::Approver, 101);
        }));

        assert!(promotion.is_err());
        assert_eq!(state.roles.get(&agent), Some(&Role::Agent));
        assert_eq!(state.audit.len(), 2);
    }

    #[test]
    fn unregistered_principals_cannot_propose() {
        let admin = Principal::anonymous();
        let outsider = Principal::from_text("aaaaa-aa").unwrap();
        let mut state = State::default();
        initialize(&mut state, admin, 42);

        let proposal = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            submit_proposal(&mut state, outsider, publish_action(), 100);
        }));

        assert!(proposal.is_err());
        assert!(state.proposals.is_empty());
        assert_eq!(state.audit.len(), 1);
    }

    #[test]
    fn a_registered_agent_can_submit_a_policy_aware_proposal() {
        let admin = Principal::anonymous();
        let agent = Principal::from_text("aaaaa-aa").unwrap();
        let mut state = State::default();
        initialize(&mut state, admin, 42);
        register_principal(&mut state, admin, agent, Role::Agent, 100);
        update_policy(
            &mut state,
            admin,
            "publish",
            Policy {
                timelock_ns: 50,
                ..Policy::default()
            },
            101,
        );

        let id = submit_proposal(&mut state, agent, publish_action(), 102);

        assert_eq!(id, 0);
        assert_eq!(state.next_id, 1);
        let proposal = state.proposals.get(&id).unwrap();
        assert_eq!(proposal.id, id);
        assert_eq!(proposal.requester, agent);
        assert!(proposal.approvals.is_empty());
        assert_eq!(proposal.status, Status::Pending);
        assert_eq!(proposal.created_at, 102);
        assert_eq!(proposal.execute_after, 152);
        assert_eq!(state.audit.len(), 4);
        let audit = state.audit.last().unwrap();
        assert!(audit.event.starts_with("propose #0: PublishPackage"));
        assert_eq!(audit.proposal_id, Some(id));
        assert_eq!(audit.attestation, AttestationTier::SelfAsserted);
        assert_eq!(audit.visibility, PublicationTier::Public);
    }

    #[test]
    fn approvals_transition_to_pending_then_approved_with_one_audit_each() {
        let admin = Principal::anonymous();
        let approver = Principal::from_slice(&[2]);
        let mut state = State::default();
        initialize(&mut state, admin, 42);
        register_principal(&mut state, admin, approver, Role::Approver, 100);
        let id = submit_proposal(&mut state, admin, publish_action(), 101);

        approve_proposal(&mut state, admin, id, 102).unwrap();

        let proposal = state.proposals.get(&id).unwrap();
        assert_eq!(proposal.status, Status::Pending);
        assert_eq!(proposal.approvals, vec![admin]);
        assert_eq!(state.audit.len(), 4);
        assert_eq!(state.audit.last().unwrap().event, "approve #0 -> Pending");

        approve_proposal(&mut state, approver, id, 103).unwrap();

        let proposal = state.proposals.get(&id).unwrap();
        assert_eq!(proposal.status, Status::Approved);
        assert_eq!(proposal.approvals, vec![admin, approver]);
        assert_eq!(state.audit.len(), 5);
        assert_eq!(state.audit.last().unwrap().event, "approve #0 -> Approved");
    }

    #[test]
    fn approval_and_rejection_failures_do_not_mutate_or_audit() {
        let admin = Principal::anonymous();
        let agent = Principal::from_slice(&[1]);
        let auditor = Principal::from_slice(&[3]);
        let mut state = State::default();
        initialize(&mut state, admin, 42);
        register_principal(&mut state, admin, agent, Role::Agent, 100);
        register_principal(&mut state, admin, auditor, Role::Auditor, 101);
        let id = submit_proposal(&mut state, agent, publish_action(), 102);
        let audit_len = state.audit.len();

        assert_eq!(
            approve_proposal(&mut state, agent, id, 103),
            Err("agents/auditors cannot approve".to_string())
        );
        assert_eq!(
            approve_proposal(&mut state, auditor, id, 103),
            Err("agents/auditors cannot approve".to_string())
        );
        assert_eq!(
            reject_proposal(&mut state, agent, id, 103),
            Err("cannot reject".to_string())
        );
        assert!(state.proposals.get(&id).unwrap().approvals.is_empty());
        assert_eq!(state.proposals.get(&id).unwrap().status, Status::Pending);
        assert_eq!(state.audit.len(), audit_len);

        approve_proposal(&mut state, admin, id, 104).unwrap();
        assert_eq!(
            approve_proposal(&mut state, admin, id, 105),
            Err("already approved".to_string())
        );
        assert_eq!(state.proposals.get(&id).unwrap().approvals, vec![admin]);
        assert_eq!(state.audit.len(), audit_len + 1);

        reject_proposal(&mut state, admin, id, 106).unwrap();
        assert_eq!(state.proposals.get(&id).unwrap().status, Status::Rejected);
        assert_eq!(state.audit.last().unwrap().event, "reject #0");
        assert_eq!(state.audit.len(), audit_len + 2);
        assert_eq!(
            approve_proposal(&mut state, admin, id, 107),
            Err("proposal not pending".to_string())
        );
        assert_eq!(state.audit.len(), audit_len + 2);

        let promotion = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            register_principal(&mut state, admin, agent, Role::Approver, 108);
        }));
        assert!(promotion.is_err());
        assert_eq!(state.roles.get(&agent), Some(&Role::Agent));
        assert_eq!(state.audit.len(), audit_len + 2);
    }

    #[test]
    fn quorum_does_not_count_agent_approvals_toward_the_human_minimum() {
        let admin = Principal::anonymous();
        let agent = Principal::from_slice(&[1]);
        let approver = Principal::from_slice(&[2]);
        let mut state = State::default();
        initialize(&mut state, admin, 42);
        register_principal(&mut state, admin, agent, Role::Agent, 100);
        register_principal(&mut state, admin, approver, Role::Approver, 101);
        let id = submit_proposal(&mut state, agent, publish_action(), 102);

        let policy = policy_for(&state, &publish_action().kind);
        state.proposals.get_mut(&id).unwrap().approvals = vec![admin, agent];
        let proposal = state.proposals.get(&id).unwrap();
        assert!(!satisfied(&policy, &state.roles, &proposal.approvals));

        state.proposals.get_mut(&id).unwrap().approvals = vec![admin, approver];
        let proposal = state.proposals.get(&id).unwrap();
        assert!(satisfied(&policy, &state.roles, &proposal.approvals));
    }

    fn payment_action(amount_e8s: u64) -> Action {
        Action {
            kind: ActionKind::Payment {
                to: Principal::from_slice(&[9]),
                amount_e8s,
                memo: "test payment".to_string(),
            },
            attestation: AttestationTier::Audited,
            visibility: PublicationTier::Committed,
        }
    }

    #[test]
    fn execution_requires_approval_and_revalidates_current_roles() {
        let admin = Principal::anonymous();
        let approver = Principal::from_slice(&[2]);
        let mut state = State::default();
        initialize(&mut state, admin, 0);
        register_principal(&mut state, admin, approver, Role::Approver, 1);
        let id = submit_proposal(&mut state, admin, publish_action(), 2);

        assert_eq!(
            execute_proposal(&mut state, admin, test_effect, id, 3),
            Err("proposal not approved".to_string())
        );
        assert_eq!(state.audit.len(), 3);

        approve_proposal(&mut state, admin, id, 4).unwrap();
        approve_proposal(&mut state, approver, id, 5).unwrap();
        assert_eq!(state.proposals.get(&id).unwrap().status, Status::Approved);
        register_principal(&mut state, admin, approver, Role::Agent, 6);

        assert_eq!(
            execute_proposal(&mut state, admin, test_effect, id, 7),
            Err("quorum no longer satisfied".to_string())
        );
        assert_eq!(state.proposals.get(&id).unwrap().status, Status::Approved);
        assert_eq!(state.audit.len(), 6);
    }

    #[test]
    fn execution_enforces_the_timelock_and_audits_success() {
        let admin = Principal::anonymous();
        let mut state = State::default();
        initialize(&mut state, admin, 0);
        update_policy(
            &mut state,
            admin,
            "critical",
            Policy {
                required_approvals: 1,
                min_human_approvals: 1,
                timelock_ns: 5_000_000_000,
                ..Policy::default()
            },
            1,
        );
        let action = Action {
            kind: ActionKind::DestructiveOp {
                target: "database".to_string(),
                description: "drop test database".to_string(),
            },
            attestation: AttestationTier::Mandated,
            visibility: PublicationTier::AuthorityOnly,
        };
        let id = submit_proposal(&mut state, admin, action, 0);
        approve_proposal(&mut state, admin, id, 1).unwrap();

        let error =
            execute_proposal(&mut state, admin, test_effect, id, 1_000_000_000).unwrap_err();
        assert!(error.contains("time-locked"));
        assert!(error.contains("4 seconds remaining"));
        assert_eq!(state.proposals.get(&id).unwrap().status, Status::Approved);
        assert_eq!(state.audit.len(), 4);

        let effect = execute_proposal(&mut state, admin, test_effect, id, 5_000_000_000).unwrap();
        assert!(effect.starts_with("EFFECT [DestructiveOp"));
        assert!(effect.contains("attestation=Mandated visibility=AuthorityOnly"));
        assert_eq!(state.proposals.get(&id).unwrap().status, Status::Executed);
        assert_eq!(state.audit.len(), 5);
        assert_eq!(
            state.audit.last().unwrap().event,
            format!("execute #0: {effect}")
        );
    }

    #[test]
    fn payment_velocity_blocks_overspend_and_resets_on_a_new_day() {
        let admin = Principal::anonymous();
        let mut state = State::default();
        initialize(&mut state, admin, 0);
        update_policy(
            &mut state,
            admin,
            "payment",
            Policy {
                required_approvals: 1,
                min_human_approvals: 1,
                max_payment_e8s_per_day: 100,
                ..Policy::default()
            },
            1,
        );
        let first = submit_proposal(&mut state, admin, payment_action(60), 2);
        approve_proposal(&mut state, admin, first, 3).unwrap();

        let effect = execute_proposal(&mut state, admin, test_effect, first, 4).unwrap();
        assert!(effect.starts_with("EFFECT [Payment"));
        assert!(effect.contains("attestation=Audited visibility=Committed"));
        assert_eq!(state.spend_today_e8s, 60);
        assert_eq!(state.spend_day, 4 / 86_400_000_000_000);
        assert_eq!(state.audit.len(), 5);

        let second = submit_proposal(&mut state, admin, payment_action(60), 5);
        approve_proposal(&mut state, admin, second, 6).unwrap();
        assert_eq!(
            execute_proposal(&mut state, admin, test_effect, second, 7),
            Err("daily payment velocity limit exceeded".to_string())
        );
        assert_eq!(
            state.proposals.get(&second).unwrap().status,
            Status::Approved
        );
        assert_eq!(state.spend_today_e8s, 60);
        assert_eq!(state.audit.len(), 7);

        let next_day = 86_400_000_000_000;
        execute_proposal(&mut state, admin, test_effect, second, next_day).unwrap();
        assert_eq!(state.spend_day, 1);
        assert_eq!(state.spend_today_e8s, 60);
        assert_eq!(
            state.proposals.get(&second).unwrap().status,
            Status::Executed
        );
        assert_eq!(state.audit.len(), 8);
    }

    #[test]
    fn agents_cannot_change_principals_or_policies() {
        let admin = Principal::anonymous();
        let agent = Principal::from_slice(&[1]);
        let outsider = Principal::from_slice(&[3]);
        let mut state = State::default();
        initialize(&mut state, admin, 42);
        register_principal(&mut state, admin, agent, Role::Agent, 100);
        let audit_len = state.audit.len();

        let registration = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            register_principal(&mut state, agent, outsider, Role::Auditor, 101);
        }));
        assert!(registration.is_err());
        let policy_update = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            update_policy(&mut state, agent, "publish", Policy::default(), 102);
        }));
        assert!(policy_update.is_err());
        assert!(!state.roles.contains_key(&outsider));
        assert_eq!(state.policies.get("publish"), Some(&Policy::default()));
        assert_eq!(state.audit.len(), audit_len);
    }

    #[test]
    fn every_successful_update_appends_exactly_one_audit_entry() {
        let admin = Principal::anonymous();
        let agent = Principal::from_slice(&[1]);
        let approver = Principal::from_slice(&[2]);
        let mut state = State::default();
        initialize(&mut state, admin, 0);
        let mut expected_len = 1;

        macro_rules! assert_one_audit {
            ($result:expr) => {
                $result;
                expected_len += 1;
                assert_eq!(state.audit.len(), expected_len);
                assert_eq!(state.audit.last().unwrap().seq, expected_len as u64);
            };
        }

        assert_one_audit!(register_principal(&mut state, admin, agent, Role::Agent, 1));
        assert_one_audit!(register_principal(
            &mut state,
            admin,
            approver,
            Role::Approver,
            2
        ));
        assert_one_audit!(update_policy(
            &mut state,
            admin,
            "publish",
            Policy::default(),
            3
        ));
        let first = state.next_id;
        assert_one_audit!(submit_proposal(&mut state, agent, publish_action(), 4));
        assert_one_audit!(approve_proposal(&mut state, admin, first, 5).unwrap());
        assert_one_audit!(approve_proposal(&mut state, approver, first, 6).unwrap());
        assert_one_audit!(execute_proposal(&mut state, admin, test_effect, first, 7).unwrap());
        let second = state.next_id;
        assert_one_audit!(submit_proposal(&mut state, agent, publish_action(), 8));
        assert_one_audit!(reject_proposal(&mut state, admin, second, 9).unwrap());
        assert!(verify_chain(&state));
    }

    #[test]
    fn audit_chain_verifies_mixed_events_and_detects_tampering() {
        let admin = Principal::anonymous();
        let mut state = State::default();
        initialize(&mut state, admin, 42);
        let attestations = [
            AttestationTier::SelfAsserted,
            AttestationTier::Audited,
            AttestationTier::Mandated,
        ];
        let visibilities = [
            PublicationTier::Public,
            PublicationTier::Committed,
            PublicationTier::AuthorityOnly,
        ];

        for index in 0..10 {
            log_event(
                &mut state,
                100 + index,
                if index % 2 == 0 {
                    admin
                } else {
                    Principal::from_slice(&[1])
                },
                format!("mixed_event_{index}"),
                Some(index),
                attestations[index as usize % attestations.len()].clone(),
                visibilities[index as usize % visibilities.len()].clone(),
            );
        }

        assert_eq!(state.audit.len(), 11);
        assert_eq!(chain_head(&state), state.audit.last().unwrap().hash);
        assert_eq!(
            audit_tail(&state, 3)
                .iter()
                .map(|entry| entry.seq)
                .collect::<Vec<_>>(),
            vec![9, 10, 11]
        );
        assert!(verify_chain(&state));

        state.audit[4].event.push_str(" tampered");
        assert!(!verify_chain(&state));
    }

    #[test]
    fn dashboard_http_response_embeds_the_exact_html_asset() {
        let response = platform::icp::dashboard_response();
        let html = include_str!("../../../frontend/dashboard.html");

        assert_eq!(response.status_code, 200);
        assert!(response
            .headers
            .iter()
            .any(|(name, value)| name == "content-type" && value == "text/html; charset=utf-8"));
        assert_eq!(response.body, html.as_bytes());
        for required in [
            "@dfinity/auth-client@2",
            "@dfinity/agent@2",
            "Internet Identity",
            "pending-proposals",
            "audit-rail",
            "chain-head",
            "chain-status",
        ] {
            assert!(
                html.contains(required),
                "missing dashboard hook `{required}`"
            );
        }
    }

    #[test]
    fn candid_file_contains_the_complete_data_model() {
        export_candid();
        let did =
            std::fs::read_to_string(concat!(env!("CARGO_MANIFEST_DIR"), "/gate.did")).unwrap();
        let normalized = did.split_whitespace().collect::<Vec<_>>().join(" ");

        for declaration in [
            "type Role = variant",
            "type AttestationTier = variant",
            "type PublicationTier = variant",
            "type ActionKind = variant",
            "type Action = record",
            "type Policy = record",
            "type Proposal = record",
            "type AuditEntry = record",
            "type Status = variant",
        ] {
            assert!(normalized.contains(declaration), "missing `{declaration}`");
        }

        for variant in [
            "Payment : record",
            "PublishPackage : record",
            "DataExport : record",
            "ConfigChange : record",
            "DestructiveOp : record",
            "IncidentReport : record",
            "Custom : record",
        ] {
            assert!(normalized.contains(variant), "missing `{variant}`");
        }

        for field in [
            "to : principal",
            "amount_e8s : nat64",
            "memo : text",
            "registry : text",
            "name : text",
            "version : text",
            "artifact_hash : text",
            "provenance : opt text",
            "dataset : text",
            "bytes : nat64",
            "destination : text",
            "target : text",
            "description : text",
            "severity : text",
            "summary : text",
            "details_uri : text",
            "kind : ActionKind",
            "payload : text",
            "required_approvals : nat32",
            "min_human_approvals : nat32",
            "timelock_ns : nat64",
            "max_payment_e8s_per_day : nat64",
            "requester : principal",
            "approvals : vec principal",
            "status : Status",
            "created_at : nat64",
            "execute_after : nat64",
            "seq : nat64",
            "ts : nat64",
            "actor : principal",
            "event : text",
            "proposal_id : opt nat64",
            "attestation : AttestationTier",
            "visibility : PublicationTier",
            "substrate : text",
            "prev_hash : text",
            "hash : text",
        ] {
            assert!(normalized.contains(field), "missing `{field}`");
        }

        assert!(normalized.contains("ping : () -> (text) query"));
        assert!(normalized.contains("chain_head : () -> (text) query"));
        assert!(normalized.contains("audit_tail : (nat64) -> (vec AuditEntry) query"));
        assert!(normalized.contains("verify_chain : () -> (bool) query"));
        assert!(normalized.contains("pending_proposals : () -> (vec Proposal) query"));
        assert!(normalized.contains("http_request : (HttpRequest) -> (HttpResponse) query"));
        assert!(normalized.contains("add_principal : (principal, Role) -> ()"));
        assert!(normalized.contains("set_policy : (text, Policy) -> ()"));
        assert!(normalized.contains("propose : (Action) -> (nat64)"));
        assert!(normalized.contains("approve : (nat64) ->"));
        assert!(normalized.contains("reject : (nat64) ->"));
        assert!(normalized.contains("execute : (nat64) ->"));
        assert!(normalized.contains("service : (principal) -> {"));
        assert!(!normalized.contains("__export_model"));
    }
}
