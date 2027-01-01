# Roleplay audio generator

This repository contains a manually triggered GitHub Action that asks Claude
to write a multi-character active-listening roleplay, sends each spoken turn
to a configurable text-to-speech (TTS) endpoint, and combines the returned
MP3 clips into one downloadable audio file.

## Configure GitHub

In the repository's **Settings → Secrets and variables → Actions**, add:

| Name | Type | Purpose |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | Secret | API key for Claude |
| `CLAUDE_MODEL` | Variable | Claude model identifier enabled for your account |
| `TTS_ENDPOINT` | Variable | HTTPS URL of a TTS adapter implementing the contract below |
| `TTS_API_KEY` | Secret | Optional bearer token for the TTS adapter |

The adapter keeps the workflow independent of a particular voice vendor. It
must accept `POST` JSON with `text`, `voice_id`, `emotion`, and `format`
(`"mp3"`), and return MP3 bytes. The emotion is a short delivery cue; an
adapter may map it to the provider's expressive controls or ignore it if
unsupported. If your TTS provider has a different API, put a small adapter in
front of it that implements this contract. The endpoint must be trusted by
repository maintainers because it receives generated dialogue and the optional
authorization token.

## Add a scenario and run

Edit `scenarios/example.json` or add another JSON file with a `title`, `context`,
`training_goal`, `max_turns`, and at least two `characters`. Each character
needs a unique `name`, a `description`, and a `voice_id` recognized by your TTS
adapter. In GitHub, open **Actions → Generate roleplay audio → Run workflow**,
choose the scenario file, and start the run. Download the `roleplay-audio`
artifact from the completed run to get the MP3 and the generated dialogue JSON.

Roleplays are training simulations, not therapy or clinical assessments.
