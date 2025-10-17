# Thesis---CBW-open-consultatie-reacties
Download all reaction PDFs for a consultation from internetconsultatie.nl.

# Usage:
python download_reactions.py \
  --url https://www.internetconsultatie.nl/cyberbeveiligingswet/reacties \
  --out cbw_reacties

# Notes:
- Some reactions have no downloadable file; those are skipped with a message.
- The script follows pagination automatically.
- Existing PDFs in the output folder are not re-downloaded (by filename).
- The script uses a small delay between requests to respect site traffic.
