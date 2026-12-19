# Omytea-Almighty organization sync contract

Canonical repository: `Omytea-Almighty/social-archive-portability`  
GitHub repository ID: `1502479660`  
Canonical origin: `https://github.com/Omytea-Almighty/social-archive-portability.git`  
Expected visibility: **public**  
Intended lane: `direct-public`

## Current state

`BLOCKED_ORG_SYNC_REGISTRATION`: the repository is not registered in the installed organization sync controller. The remote was created empty. Local commits have not been pushed. No direct push, alternate transport, hook bypass, visibility change, or modification to the control plane is authorized by this file.

## Publication contract

Before changing or publishing this repository, read this file and any applicable `AGENTS.md`. Verify the exact origin, pinned repository ID, organization owner and public visibility. In a direct-public repository, each intentional commit is a publication decision; review the entire intended content for privacy, security, licensing and public suitability before committing. Secret scanning alone is not sufficient.

The organization-managed `post-commit` and `post-rewrite` hooks must queue already-created commits. Ordinary direct push is denied. The governed controller may synchronize only after registration and its identity, policy, branch ancestry, content, and remote-head gates pass. No hook or automatic process may stage or commit dirty work, pull, merge, rebase, force push, delete refs, change repository visibility, or bypass a release gate.

If registration, identity, visibility, remote SHA, managed hooks or a required gate cannot be verified, stop visibly with `BLOCKED_*` and preserve local changes. `git push --no-verify` and changing `core.hooksPath` are forbidden. The private organization sync control-plane source is manually reviewed and is not an automatic target.
