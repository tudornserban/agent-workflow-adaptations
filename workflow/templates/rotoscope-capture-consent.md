# Rotoscope Capture Consent (Template)

Use this template for private signed releases. **Do not commit completed forms to Git.** Store signed PDFs or scans in private storage and reference only opaque IDs (`consent_ref`, `guardian_consent_ref`) in `docs/art/asset-manifest.yaml`.

## Recording Metadata (Private Storage Index)
- **Consent ID:** `consent-________` (opaque; copy into manifest `rotoscope.likeness.consent_ref`)
- **Session date (UTC):** ____________
- **Project / manifest project_id:** ____________
- **Capture operator:** ____________

## Subject
- **Legal name:** ____________ (private only — not for Git)
- **Subject is minor:** [ ] No  [ ] Yes — **Guardian consent ID:** `guardian-consent-________` (required in manifest when minor)
- **Recognizable in shipped asset:** [ ] No  [ ] Yes

## Permissions (Initial Each Opt-In)
Subject (and guardian if minor) grants permission to use the filmed performance for:

| Use | Allowed |
|---|---|
| Commercial game / app release | [ ] |
| Marketing trailers and store media | [ ] |
| Cross-project reuse within the studio portfolio | [ ] |
| **Cloud or paid third-party processing** (mocap SaaS, EbSynth cloud, paid video APIs) | [ ] |
| Model training / fine-tuning on the footage or derived frames | [ ] |

**Cloud processing in manifest:** Set `rotoscope.likeness.cloud_processing_allowed` and `opt_ins.cloud_processing` to match the table above.

## Credit & Compensation
- **Credit preference:** ____________
- **Compensation (if any):** ____________

## Withdrawal
Subject may withdraw consent for **future** uses by notifying the studio in writing. Withdrawal does not require deletion of already-shipped builds unless legally required; update manifest `consent_status` to `withdrawn` and block new processing immediately.

## Signatures
- **Subject signature / date:** ____________
- **Guardian signature / date (if minor):** ____________
- **Studio representative / date:** ____________