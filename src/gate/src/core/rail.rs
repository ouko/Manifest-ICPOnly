use candid::Principal;
use sha2::{Digest, Sha256};

use super::model::{AttestationTier, AuditEntry, PublicationTier, State};

fn entry_hash(prev_hash: &str, seq: u64, ts: u64, actor: Principal, event: &str) -> String {
    let mut hasher = Sha256::new();
    hasher.update(prev_hash.as_bytes());
    hasher.update([0]);
    hasher.update(seq.to_string().as_bytes());
    hasher.update([0]);
    hasher.update(ts.to_string().as_bytes());
    hasher.update([0]);
    hasher.update(actor.to_text().as_bytes());
    hasher.update([0]);
    hasher.update(event.as_bytes());
    hasher.update([0]);
    hasher
        .finalize()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

pub(crate) fn log_event(
    state: &mut State,
    ts: u64,
    actor: Principal,
    event: String,
    proposal_id: Option<u64>,
    attestation: AttestationTier,
    visibility: PublicationTier,
) {
    let seq = state.audit.last().map_or(1, |entry| entry.seq + 1);
    let prev_hash = state
        .audit
        .last()
        .map(|entry| entry.hash.clone())
        .unwrap_or_else(|| "GENESIS".to_string());
    let hash = entry_hash(&prev_hash, seq, ts, actor, &event);

    state.audit.push(AuditEntry {
        seq,
        ts,
        actor,
        event,
        proposal_id,
        attestation,
        visibility,
        prev_hash,
        hash,
        substrate: "icp".to_string(),
    });
}

pub(crate) fn chain_head(state: &State) -> String {
    state
        .audit
        .last()
        .map(|entry| entry.hash.clone())
        .unwrap_or_else(|| "EMPTY".to_string())
}

pub(crate) fn audit_tail(state: &State, n: u64) -> Vec<AuditEntry> {
    let count = usize::try_from(n).unwrap_or(usize::MAX);
    let start = state.audit.len().saturating_sub(count);
    state.audit[start..].to_vec()
}

pub(crate) fn verify_chain(state: &State) -> bool {
    let mut expected_prev_hash = "GENESIS";

    for (index, entry) in state.audit.iter().enumerate() {
        let expected_seq = (index + 1) as u64;
        if entry.seq != expected_seq || entry.prev_hash != expected_prev_hash {
            return false;
        }
        if entry.hash
            != entry_hash(
                &entry.prev_hash,
                entry.seq,
                entry.ts,
                entry.actor,
                &entry.event,
            )
        {
            return false;
        }
        expected_prev_hash = &entry.hash;
    }

    true
}
