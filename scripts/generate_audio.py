import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "output"
ANTHROPIC_MESSAGES_URL = "https://api.anthropic.com/v1/messages"


def required_env(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise ValueError(f"Required environment variable is missing: {name}")
    return value


def read_scenario():
    scenario_path = (ROOT / os.environ.get("SCENARIO_FILE", "")).resolve()
    try:
        scenario_path.relative_to(ROOT)
    except ValueError:
        raise ValueError("Scenario file must be inside the repository") from None
    if scenario_path.suffix.lower() != ".json" or not scenario_path.is_file():
        raise ValueError("Scenario file must be an existing JSON file in the repository")

    scenario = json.loads(scenario_path.read_text(encoding="utf-8"))
    if not isinstance(scenario, dict):
        raise ValueError("Scenario JSON must contain an object")
    characters = scenario.get("characters")
    if not isinstance(characters, list) or len(characters) < 2:
        raise ValueError("Scenario must define at least two characters")
    if not all(
        isinstance(character, dict)
        and isinstance(character.get("name"), str)
        and character["name"].strip()
        and isinstance(character.get("description"), str)
        and character["description"].strip()
        and isinstance(character.get("voice_id"), str)
        and character["voice_id"].strip()
        for character in characters
    ):
        raise ValueError("Each character needs a name, description, and voice_id")
    if len({character["name"] for character in characters}) != len(characters):
        raise ValueError("Character names must be unique")
    max_turns = scenario.get("max_turns", 14)
    if type(max_turns) is not int or not 8 <= max_turns <= 40:
        raise ValueError("max_turns must be an integer from 8 to 40")
    return scenario


def request_json(url, payload, headers):
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={**headers, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Request failed with HTTP {error.code}") from None


def generate_dialogue(scenario, api_key, model):
    characters = scenario["characters"]
    prompt = f"""Write a natural, emotionally nuanced spoken roleplay for active-listening practice.

Scenario: {scenario.get("context", "")}
Training goal: {scenario.get("training_goal", "")}
Characters: {json.dumps(characters, ensure_ascii=False)}
Maximum total turns: {scenario.get("max_turns", 14)}

Give each character a distinct voice and perspective. Let emotion come through in
word choice and pacing, without melodrama. Build tension gradually, include
realistic pauses or uncertainty through concise speech (not stage directions),
and avoid making either character a caricature. The conversation should model
human complexity rather than resolve everything neatly.

Return only valid JSON with this shape:
{{"title":"short title","turns":[{{"speaker":"exact character name","text":"spoken words","emotion":"brief delivery cue"}}]}}
Include 8 to the maximum number of turns. Use only the listed character names.
Each turn must contain spoken words suitable for audio; do not include narration,
sound effects, markdown, or feedback to the trainee."""
    result = request_json(
        ANTHROPIC_MESSAGES_URL,
        {
            "model": model,
            "max_tokens": 5000,
            "messages": [{"role": "user", "content": prompt}],
        },
        {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
    )
    text_blocks = [
        block["text"]
        for block in result.get("content", [])
        if block.get("type") == "text"
    ]
    if not text_blocks:
        raise ValueError("Claude returned no dialogue text")
    dialogue = json.loads("\n".join(text_blocks))
    turns = dialogue.get("turns")
    names = {character["name"] for character in characters}
    max_turns = scenario.get("max_turns", 14)
    if not isinstance(turns, list) or not 8 <= len(turns) <= max_turns:
        raise ValueError("Claude response has an invalid number of dialogue turns")
    for turn in turns:
        if (
            not isinstance(turn, dict)
            or turn.get("speaker") not in names
            or not isinstance(turn.get("text"), str)
            or not turn["text"].strip()
            or not isinstance(turn.get("emotion", "natural"), str)
        ):
            raise ValueError("Claude returned an invalid dialogue turn")
    return dialogue


def synthesize_turn(endpoint, api_key, voice_id, text, emotion, destination):
    headers = {"Accept": "audio/mpeg"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(
            {
                "text": text,
                "voice_id": voice_id,
                "emotion": emotion,
                "format": "mp3",
            }
        ).encode("utf-8"),
        headers={**headers, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            audio = response.read()
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"TTS request failed with HTTP {error.code}") from None
    if not audio:
        raise ValueError("TTS endpoint returned an empty audio response")
    destination.write_bytes(audio)


def main():
    api_key = required_env("ANTHROPIC_API_KEY")
    model = required_env("CLAUDE_MODEL")
    endpoint = required_env("TTS_ENDPOINT")
    parsed_endpoint = urllib.parse.urlparse(endpoint)
    if parsed_endpoint.scheme != "https" or not parsed_endpoint.netloc:
        raise ValueError("TTS_ENDPOINT must be an HTTPS URL")
    tts_api_key = os.environ.get("TTS_API_KEY", "").strip()
    scenario = read_scenario()
    dialogue = generate_dialogue(scenario, api_key, model)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    characters = {character["name"]: character for character in scenario["characters"]}
    manifest_path = OUTPUT_DIR / "concat.txt"
    manifest_lines = []
    for index, turn in enumerate(dialogue["turns"], start=1):
        audio_path = OUTPUT_DIR / f"turn-{index:03}.mp3"
        synthesize_turn(
            endpoint,
            tts_api_key,
            characters[turn["speaker"]]["voice_id"],
            turn["text"],
            turn.get("emotion", "natural"),
            audio_path,
        )
        manifest_lines.append(f"file '{audio_path.name}'")

    manifest_path.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")
    title = dialogue.get("title", "roleplay")
    if not isinstance(title, str):
        title = "roleplay"
    safe_title = re.sub(r"[^a-zA-Z0-9_-]+", "-", title).strip("-")[:80]
    audio_output = OUTPUT_DIR / f"{safe_title or 'roleplay'}.mp3"
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(manifest_path),
            "-c:a",
            "libmp3lame",
            "-q:a",
            "3",
            str(audio_output),
        ],
        check=True,
    )
    (OUTPUT_DIR / "dialogue.json").write_text(
        json.dumps(dialogue, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    manifest_path.unlink()
    for audio_path in OUTPUT_DIR.glob("turn-*.mp3"):
        audio_path.unlink()
    print(f"Created {audio_output.name} and dialogue.json")


if __name__ == "__main__":
    main()
