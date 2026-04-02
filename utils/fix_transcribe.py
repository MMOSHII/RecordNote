import json
import ollama

MODEL = "llama3.1:8B"
INPUT_FILE = "output/tester.json"
OUTPUT_FILE = "output/tester-corrected.json"

PREV_CONTEXT = 2
NEXT_CONTEXT = 1

# Dictionary to map Whisper's 2-letter ISO codes to full language names for the LLM
LANGUAGE_MAP = {
    "id": "Indonesian",
    "en": "English",
    "jv": "Javanese",
    "su": "Sundanese",
    "ms": "Malay",
    # Add more languages here if you expect others
}

def get_language_name(code):
    """Safely return the full language name, or default to the code itself."""
    return LANGUAGE_MAP.get(code, f"language code '{code}'")

def model_exists(model_name):
    models = ollama.list()
    for m in models.get("models", []):
        if m.get("model") == model_name:
            return True
    return False

def ensure_model(model_name):
    if not model_exists(model_name):
        print(f"Downloading {model_name} ...")
        ollama.pull(model_name)
    else:
        print(f"{model_name} already installed")

def ask_ollama(context, sentence, lang_code):
    lang_name = get_language_name(lang_code)

    prompt = f"""
You are an expert editor fixing Speech Recognition (ASR) phonetics and misheard words for the {lang_name} language.

STRICT RULES:
- Fix clearly misheard words using the surrounding context. Ensure corrections naturally fit the {lang_name} language.
- Do NOT rewrite the sentence structure.
- Do NOT improve grammar or remove casual slang/filler words.
- Do NOT add any explanations, intros, or quotation marks.
- If the sentence is already correct, return it EXACTLY as provided.

Surrounding Conversation Context:
{context}

Target Sentence to Fix:
{sentence}
"""

    response = ollama.generate(
        model=MODEL,
        prompt=prompt,
        options={
            "temperature": 0.0,
            "top_p": 0.1 
        }
    )

    return response["response"].strip().strip('"').strip("'")


if __name__=="__main__":
    ensure_model(MODEL)

    with open(INPUT_FILE, "r", encoding="utf-8") as f:
        transcript = json.load(f)

    corrected = []
    total_segs = len(transcript)

    print("Starting dynamic multi-language correction...")

    for i, seg in enumerate(transcript):
        original_text = seg["text"]
        
        # 1. Extract the language code, defaulting to 'id' if the meta key is completely missing
        lang_code = seg.get("meta", {}).get("language", "id")
        
        start_idx = max(0, i - PREV_CONTEXT)
        end_idx = min(total_segs, i + NEXT_CONTEXT + 1)

        context_lines = []
        for j in range(start_idx, end_idx):
            if j != i:
                context_lines.append(f"Speaker {transcript[j]['speaker']}: {transcript[j]['text']}")

        context = "\n".join(context_lines)

        # 2. Pass the language code to the Ollama function
        new_text = ask_ollama(context, original_text, lang_code)

        seg["text"] = new_text
        
        if "whisper" in seg and len(seg["whisper"]) > 0:
            seg["whisper"][0]["text"] = new_text

        corrected.append(seg)
        
        print(f"Lang     : {lang_code}")
        print(f"Original : {original_text}")
        print(f"Corrected: {new_text}")
        print("-" * 40)

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(corrected, f, indent=4, ensure_ascii=False)

    print(f"Correction complete. Saved to {OUTPUT_FILE}")