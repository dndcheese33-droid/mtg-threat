# Project progress

## Current status

- Built a 40-card Commander starter hash database at `src/recognition/card_hashes.json` from Scryfall card images.
- Image downloads use a descriptive User-Agent, wait 120 ms between requests, and keep HTTPS verification enabled. Only 40 images have been downloaded.
- Next: stream Commander Spellbook variants into a compact combo-count index, add a rule-based threat score, and connect recognition to scoring in a CLI demo.
- No evaluation metrics have been reported yet; a separate test image set is still needed.

## Milestones

### Card hash database

- Added `src/recognition/build_card_db.py` and generated 40 perceptual hashes.
- The generator reads the existing Scryfall Oracle bulk file and downloads no more than the selected starter set.
