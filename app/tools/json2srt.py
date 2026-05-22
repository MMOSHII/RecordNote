import json
from pathlib import Path

def sec_to_srt(t: float) -> str:
    """
    Converts seconds to SRT time format (HH:MM:SS,mmm).
    Uses divmod on total milliseconds to perfectly handle rounding rollovers.
    """
    ms_total = int(round(t * 1000))
    s, ms = divmod(ms_total, 1000)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def json_to_srt(json_file: str | Path, srt_file: str | Path) -> None:
    """Reads a JSON transcript and writes an SRT subtitle file directly to disk."""
    json_path = Path(json_file)
    srt_path = Path(srt_file)

    # Ensure output directory exists just in case
    srt_path.parent.mkdir(parents=True, exist_ok=True)

    with json_path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    # Write directly to the file to avoid storing the entire transcript in memory
    with srt_path.open("w", encoding="utf-8") as out_f:
        index = 1
        prev_speaker = None

        for entry in data:
            speaker = entry.get("speaker", "Unknown")

            for seg in entry.get("whisper", []):
                start = sec_to_srt(seg["start"])
                end = sec_to_srt(seg["end"])
                text = seg["text"].strip()

                # Only show speaker if it changed
                if speaker != prev_speaker:
                    text = f"Speaker {speaker}: {text}"

                # Write standard SRT block
                out_f.write(f"{index}\n")
                out_f.write(f"{start} --> {end}\n")
                out_f.write(f"{text}\n\n")

                prev_speaker = speaker
                index += 1

if __name__ == "__main__":
    json_to_srt("output/tester.json", "output/tester.srt")