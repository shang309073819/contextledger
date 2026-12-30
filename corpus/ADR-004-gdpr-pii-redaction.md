# ADR-004: EU GDPR PII Redaction & Retention Policy for Webhook Audit Logs

- **Status:** Accepted (Added via Self-Learning Gap Remediation)
- **Owner:** Security & Privacy Compliance Team
- **Applies To:** All EU/EEA webhook audit logs, decision traces, and archived event artifacts

## Mandatory Compliance Rules (`PRIV-GDPR-04`)

1. **Mandatory PII Masking Before Storage**: Before writing any webhook payload or decision trace to PostgreSQL, YugabyteDB, or Meko Artifacts, services MUST scrub `email`, `iban`, `card_holder_name`, and `ip_address` using deterministic salted SHA-256 pseudonyms (`pii_hash:<12-hex>`) or redaction tokens (`[REDACTED_PII]`).
2. **Retention Window**: Raw EU/EEA webhook audit metadata MUST expire automatically after **90 days** via scheduled partition drop (`audit_retention_days = 90`). Aggregated non-PII financial journal rows remain retained for **7 years** to satisfy statutory accounting obligations.
3. **Right-to-Erasure Tombstones**: Erasure requests under GDPR Article 17 MUST delete the per-subject salt in `pii_salts` within **72 hours**, rendering all historical pseudonymized hashes cryptographically unlinkable without mutating immutable financial ledger totals.
4. **Cross-Border Export Guard**: Debug artifacts exported for engineering troubleshooting MUST pass `verify_no_raw_pii()` before upload; raw IBANs or email addresses in audit bundles trigger an immediate CI/PR block.
