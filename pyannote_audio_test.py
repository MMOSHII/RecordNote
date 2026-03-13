import os
import json
import torch
from dotenv import load_dotenv
from pyannote.audio import Pipeline
from pyannote.audio.pipelines.utils.hook import ProgressHook

load_dotenv()
hf_token = os.getenv("HUGGINGFACE_ACCESS_TOKEN")

pipeline = Pipeline.from_pretrained(
    "pyannote/speaker-diarization-community-1",
    token=hf_token
)

print("Start Speaker Diarization...")
pipeline.to(torch.device("cuda"))

with ProgressHook() as hook:
    output = pipeline("output/tester.wav", hook=hook)

results = []

for turn, speaker in output.speaker_diarization:
    results.append({
        "start": round(turn.start, 2),
        "end": round(turn.end, 2),
        "speaker": int(speaker)
    })

with open("output/tester_pyannote.json", "w") as f:
    json.dump(results, f, indent=4)

print("File saved in output")