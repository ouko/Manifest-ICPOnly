use candid::{CandidType, Deserialize, Principal};
use std::cell::RefCell;

pub use ic_cdk::{init, query, update};

use crate::core::model::{describe, Action, AuditEntry, Policy, Proposal, Role, State, Status};

#[derive(CandidType, Deserialize)]
#[allow(dead_code)]
pub struct HttpRequest {
    pub method: String,
    pub url: String,
    pub headers: Vec<(String, String)>,
    pub body: Vec<u8>,
}

#[derive(CandidType, Deserialize)]
pub struct HttpResponse {
    pub status_code: u16,
    pub headers: Vec<(String, String)>,
    pub body: Vec<u8>,
}

const DASHBOARD: &str = include_str!("../../../../frontend/dashboard.html");
use crate::core::rail;
use crate::core::transitions;

thread_local! {
    static STATE: RefCell<State> = RefCell::new(State::default());
}

pub(crate) fn initialize(admin: Principal) {
    let ts = ic_cdk::api::time();
    STATE.with(|state| transitions::initialize(&mut state.borrow_mut(), admin, ts));
}

pub(crate) fn add_principal(principal: Principal, role: Role) {
    let caller = ic_cdk::caller();
    let ts = ic_cdk::api::time();
    STATE.with(|state| {
        transitions::register_principal(&mut state.borrow_mut(), caller, principal, role, ts)
    });
}

pub(crate) fn set_policy(tag: String, policy: Policy) {
    let caller = ic_cdk::caller();
    let ts = ic_cdk::api::time();
    STATE.with(|state| {
        transitions::update_policy(&mut state.borrow_mut(), caller, &tag, policy, ts)
    });
}

pub(crate) fn propose(action: Action) -> u64 {
    let caller = ic_cdk::caller();
    let ts = ic_cdk::api::time();
    STATE.with(|state| transitions::submit_proposal(&mut state.borrow_mut(), caller, action, ts))
}

pub(crate) fn approve(id: u64) -> Result<(), String> {
    let caller = ic_cdk::caller();
    let ts = ic_cdk::api::time();
    STATE.with(|state| transitions::approve_proposal(&mut state.borrow_mut(), caller, id, ts))
}

pub(crate) fn reject(id: u64) -> Result<(), String> {
    let caller = ic_cdk::caller();
    let ts = ic_cdk::api::time();
    STATE.with(|state| transitions::reject_proposal(&mut state.borrow_mut(), caller, id, ts))
}

pub(crate) fn execute(id: u64) -> Result<String, String> {
    let caller = ic_cdk::caller();
    let ts = ic_cdk::api::time();
    STATE.with(|state| {
        transitions::execute_proposal(&mut state.borrow_mut(), caller, execute_effect, id, ts)
    })
}

pub(crate) fn chain_head() -> String {
    STATE.with(|state| rail::chain_head(&state.borrow()))
}

pub(crate) fn audit_tail(n: u64) -> Vec<AuditEntry> {
    STATE.with(|state| rail::audit_tail(&state.borrow(), n))
}

pub(crate) fn verify_chain() -> bool {
    STATE.with(|state| rail::verify_chain(&state.borrow()))
}

pub(crate) fn pending_proposals() -> Vec<Proposal> {
    STATE.with(|state| {
        let mut proposals: Vec<_> = state
            .borrow()
            .proposals
            .values()
            .filter(|proposal| proposal.status == Status::Pending)
            .cloned()
            .collect();
        proposals.sort_by_key(|proposal| proposal.id);
        proposals
    })
}

pub(crate) fn dashboard_response() -> HttpResponse {
    HttpResponse {
        status_code: 200,
        headers: vec![
            (
                "content-type".to_string(),
                "text/html; charset=utf-8".to_string(),
            ),
            ("cache-control".to_string(), "no-store".to_string()),
            ("x-content-type-options".to_string(), "nosniff".to_string()),
        ],
        body: DASHBOARD.as_bytes().to_vec(),
    }
}

// PHASE-2: Replace this stub with chain-key signing.
// PHASE-6: Swap the signature scheme for threshold-PQC.
fn execute_effect(action: &Action) -> String {
    format!(
        "EFFECT [{}] attestation={:?} visibility={:?}",
        describe(&action.kind),
        action.attestation,
        action.visibility
    )
}
