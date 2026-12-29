# Security checklist: what exists, where, and what doesn't

| Item | Status | Implementation / gap |
|---|---|---|
| Input validation (type, size, format) | Done | `routers/documents.py`: extension, 50 MB cap, magic-byte check, server-generated storage key, empty and corrupt files rejected |
| Prompt injection detection and blocking | Done (heuristic) | `services/safety.py`: rules, token heuristics, special-token stripping, 500-char cap; blocked and audited. Not a guarantee against a determined attacker |
| Indirect injection (instructions inside a document) | Mitigated | Document text is XML-escaped in the prompt, the system prompt says it is data, and suspicious chunks are logged (`indirect_injection_suspected`) |
| Alert on repeated attempts | Done | 5+ blocked per user per hour raises one `injection_alert` (audit + critical log) |
| LLM-based injection guard | Not built | The earlier resume draft mentions "LLM guards"; there are none |
| SQL injection | Done | SQLAlchemy parameterised queries throughout |
| CORS | Done | Explicit origins; production refuses `*` |
| Rate limiting | Done | 100/hour per user, 20/hour per IP on login/register. In-process, or Redis (tested with fakeredis) |
| JWT expiry and refresh | Done | 60-minute tokens, `POST /api/auth/refresh`. No revocation list: a stolen token is valid until it expires |
| Password storage | Done | bcrypt. No password reset, email verification or MFA yet |
| Role-based access | Done | `permissions.py`; document-level grants; 404 rather than 403 for other people's documents |
| Redaction by role | Done (heuristic) | `services/redaction.py`: amounts, emails, phone numbers, ID numbers, counterparty names for viewers. Regex-based; will miss unusual formats |
| PII detection | Partial | Pattern-based redaction only; no ML-based detector |
| Audit logging | Done | Uploads, views, downloads, queries, denials, role changes, admin access, injection events. 365-day retention job |
| Sensitive data masking in logs | Done | Secret keys and emails masked; raw question text never logged |
| Encryption at rest | Config-dependent | S3 objects use SSE (`AES256`/`aws:kms`), verified with moto. Local disk and PostgreSQL rely on volume/database encryption you provide |
| HTTPS only | Done (production) | `FORCE_HTTPS` redirect and HSTS; needs correct proxy headers (`FORWARDED_ALLOW_IPS`) |
| Security headers | Done | nosniff, X-Frame-Options, Referrer-Policy, `Cache-Control: no-store` on `/api` |
| API key rotation | Done | Multiple keys with failover on 401/403; key file re-read on every call |
| Production safety checks | Done | The API refuses to start with weak secrets or unsafe settings |
| Dependency scanning | Advisory | CI runs `pip-audit` and `npm audit`, non-blocking |
| Malware scanning of uploads | Not built | Uploaded files are parsed, not scanned |
| Compliance (HIPAA, SOC 2) | Not claimed | The controls above help, but no certification or audit has been done. Don't describe the project as compliant |

## Known risks
- Heuristic injection rules can block a legitimate question that quotes attack-like language, and can miss novel phrasing.
- The validator cannot detect meaning-flipping paraphrases (measured in `eval/`).
- Admins can open any document (audited). If that is unacceptable, change `deps.accessible_document`.
- Deleting a document removes its file, vectors, chunks and conversations. Audit rows remain, by design.
