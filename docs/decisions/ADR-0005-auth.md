# ADR-0005 Authentication and RBAC
Status: accepted. Humans: JWT HS256, roles engineer/approver/auditor/admin. Agent service: static service Bearer token
restricted to `/agent-gateway/*`. UI→agent goes through the backend BFF with a key whose sha256 only is stored by the
agent. Creator of a recommendation cannot approve it. Production refuses default secrets.
Trade-off: static users/shared-secret JWT are an MVP; replace with an IdP/asymmetric keys.
