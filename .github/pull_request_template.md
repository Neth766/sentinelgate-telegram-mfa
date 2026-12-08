## Summary
<!-- What does this change and why? -->

## Security checklist
- [ ] No secrets (tokens, OTPs, recovery codes, passwords) are logged, persisted in plaintext, or returned by APIs
- [ ] Auth/session/linking/recovery changes update THREAT_MODEL.md and include tests for the attack prevented
- [ ] State transitions remain compare-and-set
- [ ] Schema changes include a reviewed Alembic migration

## Testing
- [ ] `pytest` passes
- [ ] `npm run typecheck && npm run build` pass
- [ ] Playwright E2E pass (if UI/flows changed)
- [ ] Screenshots attached for UI changes (both themes)
