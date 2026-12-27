# Local only, for one Creator, Mac first

_Superseded in part by ADR 0006: a Job's work may also run on a machine the Creator rents and controls. No hosted model services, accounts, credits or sharing features still holds._

The studio runs entirely on the Creator's machine: no cloud model APIs, no accounts, no credits, and no network after the models are downloaded. It targets Apple Silicon Macs first; model runners stay behind a seam so NVIDIA support can come later without a rewrite. We chose this over an opt-in cloud key or a hybrid fallback because "nothing leaves your Mac, nothing to pay" is the product's whole pitch, and the clearest filter for which Higgsfield and ChatGPT features belong. It also keeps us out of the cross-platform space that existing local studios already occupy.

## Consequences

Features from Higgsfield and ChatGPT that assume a platform, a team or a business are out: accounts, credits and plans, sharing and publishing feeds, comments and contests, marketing and ad studios, avatar and influencer tools, social posting, website builders, GPU rental and workspaces. Sharing survives only as a copyable Recipe.
