import json
from pathlib import Path

def json_to_txt(json_file: str | Path, txt_file: str | Path) -> None:
    """Reads a JSON transcript and writes a readable plain text file."""
    json_path = Path(json_file)
    txt_path = Path(txt_file)

    # Ensure output directory exists just in case
    txt_path.parent.mkdir(parents=True, exist_ok=True)

    with json_path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    # Write directly to the file to save memory
    with txt_path.open("w", encoding="utf-8") as out_f:
        prev_speaker = None

        for entry in data:
            speaker = entry.get("speaker", "Unknown")
            
            # Use the top-level text block for a cleaner output
            text = entry.get("text", "").strip()

            if not text:
                continue

            if speaker != prev_speaker:
                # Add a double newline before a new speaker (unless it's the very first line)
                if prev_speaker is not None:
                    out_f.write("\n")
                
                # Start a new speaker block
                out_f.write(f"Speaker {speaker}:{text}")
            else:
                # If the same speaker is still talking in the next JSON block, 
                # just append the text to their current paragraph with a space.
                out_f.write(f" {text}")

            prev_speaker = speaker

        # Ensure the file ends with a clean newline
        out_f.write("\n")

if __name__ == "__main__":
    json_to_txt("output/tester.json", "output/tester.txt")