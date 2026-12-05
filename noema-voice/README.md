# NOEMA Voice

Group voice rooms for the NOEMA gateway. Talk live with others over the same network the gateway already uses.

## What it is
- A voice server on the gateway (rooms).
- A client on the gateway mini-PC (mic + headphones / USB sound card).
- Other people join from their phone or computer with a compatible app.

## Commands
- `noema-voice` — graphical client (for the mini-PC at the gateway)
- `noema-voice-server` — room server
- `noema-voice-client` — terminal client

## Quick local check
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install .
noema-voice-server --config server.noema.json
# other terminal:
noema-voice
```

## Note
Built from public-domain voice room software (Unlicense) and adapted for NOEMA. No upstream branding in the product UI.
