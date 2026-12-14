use candid::{CandidType, Deserialize, Principal};
use std::collections::HashMap;

#[derive(CandidType, Deserialize, Clone, Debug, PartialEq, Eq)]
pub enum Role {
    Admin,
    Approver,
    Agent,
    Auditor,
}

#[derive(CandidType, Deserialize, Clone, Debug, PartialEq, Eq)]
pub enum AttestationTier {
    SelfAsserted,
    Audited,
    Mandated,
}

#[derive(CandidType, Deserialize, Clone, Debug, PartialEq, Eq)]
pub enum PublicationTier {
    Public,
    Committed,
    AuthorityOnly,
}

#[derive(CandidType, Deserialize, Clone, Debug, PartialEq, Eq)]
pub enum ActionKind {
    Payment {
        to: Principal,
        amount_e8s: u64,
        memo: String,
    },
    PublishPackage {
        registry: String,
        name: String,
        version: String,
        artifact_hash: String,
        provenance: Option<String>,
    },
    DataExport {
        dataset: String,
        bytes: u64,
        destination: String,
    },
    ConfigChange {
        target: String,
        description: String,
    },
    DestructiveOp {
        target: String,
        description: String,
    },
    IncidentReport {
        severity: String,
        summary: String,
        details_uri: String,
    },
    Custom {
        kind: String,
        payload: String,
    },
}

impl ActionKind {
    pub fn kind_tag(&self) -> &'static str {
        match self {
            Self::Payment { .. } => "payment",
            Self::PublishPackage { .. } => "publish",
            Self::DataExport { .. } => "export",
            Self::ConfigChange { .. } | Self::DestructiveOp { .. } => "critical",
            Self::IncidentReport { .. } => "incident",
            Self::Custom { .. } => "custom",
        }
    }
}

#[derive(CandidType, Deserialize, Clone, Debug, PartialEq, Eq)]
pub struct Action {
    pub kind: ActionKind,
    pub attestation: AttestationTier,
    pub visibility: PublicationTier,
}

#[derive(CandidType, Deserialize, Clone, Debug, PartialEq, Eq)]
pub struct Policy {
    pub required_approvals: u32,
    pub min_human_approvals: u32,
    pub timelock_ns: u64,
    pub max_payment_e8s_per_day: u64,
}

impl Default for Policy {
    fn default() -> Self {
        Self {
            required_approvals: 2,
            min_human_approvals: 2,
            timelock_ns: 0,
            max_payment_e8s_per_day: 1_000_000_000,
        }
    }
}

#[derive(CandidType, Deserialize, Clone, Debug, PartialEq, Eq)]
pub enum Status {
    Pending,
    Approved,
    Executed,
    Rejected,
}

#[derive(CandidType, Deserialize, Clone, Debug, PartialEq, Eq)]
pub struct Proposal {
    pub id: u64,
    pub action: Action,
    pub requester: Principal,
    pub approvals: Vec<Principal>,
    pub status: Status,
    pub created_at: u64,
    pub execute_after: u64,
}

#[derive(CandidType, Deserialize, Clone, Debug, PartialEq, Eq)]
pub struct AuditEntry {
    pub seq: u64,
    pub ts: u64,
    pub actor: Principal,
    pub event: String,
    pub proposal_id: Option<u64>,
    pub attestation: AttestationTier,
    pub visibility: PublicationTier,
    pub prev_hash: String,
    pub hash: String,
    pub substrate: String,
}

#[derive(Default)]
pub struct State {
    pub roles: HashMap<Principal, Role>,
    pub policies: HashMap<String, Policy>,
    pub proposals: HashMap<u64, Proposal>,
    pub audit: Vec<AuditEntry>,
    pub next_id: u64,
    pub spend_day: u64,
    pub spend_today_e8s: u64,
}

pub(crate) fn describe(kind: &ActionKind) -> String {
    format!("{kind:?}")
}
