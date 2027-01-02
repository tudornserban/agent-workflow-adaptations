# Rotoscope Shot List (Generic Session Template)

**Project:** `sample-game` (replace with consumer `project_id`)  
**Session goal:** One 30–45 minute capture for reference, mocap, and optional 2D vignette plates  
**Manifest hook:** Link produced assets to `rotoscope.captures[]` with hashed take IDs and `private_storage_ref`

| # | Shot | Duration | Camera | Intended manifest use |
|---|---|---|---|---|
| 1 | A-pose, slow turn | ~10 s | Full body, level | Calibration / style reference |
| 2 | Walk on spot + across frame (side, then ¾) | 3–5 s each | Full body | `rotoscope_motion` locomotion |
| 3 | Lift and carry box or barrel | 3–5 s | Full body | Gameplay haul cycle |
| 4 | Dig with broom-handle stand-in | 3–5 s | Full body | Tool-use cycle |
| 5 | Kneel, place and water imaginary plant | 3–5 s | Full body | Care / tending beat |
| 6 | Shield face, lean into wind | 3–5 s | Full body | Environmental reaction |
| 7 | Sit, council gestures, stand | 3–5 s | Medium | Cutscene / vignette reference |
| 8 | Head-and-shoulders: breathe, blink, weary drop | 3–5 s | Close | `rotoscope_portraits` layers |
| 9 | Throw flour or wave cloth on dark backdrop | 3–5 s | Medium | `rotoscope_vfx` plate |
| 10 | Hand: stamp press and pen stroke | 3–5 s | Close | `rotoscope_ui` motion |

## Capture Checklist
- Tripod, landscape, 1080p or 4K, 60 fps, locked exposure/focus/WB, HDR off
- Plain backdrop, soft even light, no logos or bystanders
- Clap or hand signal at start of each take; note take number in private log
- Copy takes to private storage; record SHA-256 in manifest; strip GPS/metadata from working copies
- Complete consent template **before** any processing (see `rotoscope-capture-consent.md`)