import os
import time
import shutil
import traceback
from typing import Optional
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from google.oauth2 import id_token
from google.auth.transport import requests

from tools import json_to_txt, extract_records, generate_timeline, load_transcript_vizualize
from utils import diarize_and_transcribe, load_transcript, make_provider, summarize_pipeline, save_results

# --- CONFIGURATION ---
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")
BASE_DIR = "Data"

app = FastAPI(
    title="Audio Processing API",
    description="Modular API for transcribing, summarizing, and visualizing audio with OAuth."
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], 
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- SECURITY HELPER ---
def verify_google_token(token: str) -> str:
    """Verifies the Google JWT and returns the secure user ID."""
    try:
        idinfo = id_token.verify_oauth2_token(token, requests.Request(), GOOGLE_CLIENT_ID)
        return idinfo['sub']
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid or expired Google authentication token.")

# --- PYDANTIC MODELS ---
class SummarizeRequest(BaseModel):
    google_token: str
    file_name: str
    provider: str = "ollama"
    model: Optional[str] = None
    api_key: Optional[str] = None

class VisualizeRequest(BaseModel):
    google_token: str
    file_name: str

# ==========================================
# JOB 1: UPLOAD AND TRANSCRIBE
# ==========================================
@app.post("/api/v1/transcribe")
async def transcribe_audio(
    file: UploadFile = File(...),
    google_token: str = Form(...),
    transcribe_lang: str = Form(None)
):
    try:
        # 1. Verify token and get secure user ID
        user_id = verify_google_token(google_token)

        start_time = time.time()
        name_file = os.path.splitext(file.filename)[0]
        
        # 2. Setup user directory
        user_dir = os.path.join(BASE_DIR, user_id)
        os.makedirs(user_dir, exist_ok=True)
        
        audio_path = os.path.join(user_dir, f"{name_file}.wav")
        out_json = os.path.join(user_dir, f"{name_file}.json")
        out_txt = os.path.join(user_dir, f"{name_file}.txt")

        # 3. Save file
        with open(audio_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        # 4. Process
        print(f"\nTranscribing {name_file} for user {user_id}...")
        diarize_and_transcribe(audio_path, out_json, lang=transcribe_lang)
        json_to_txt(out_json, out_txt)

        with open(out_txt, "r", encoding="utf-8") as f:
            transcript_content = f.read()

        end_time = time.time()

        return JSONResponse(
            status_code=200,
            content={
                "message": "Transcription complete",
                "file_name": name_file,
                "transcript_content": transcript_content, 
                "process_time_seconds": round(end_time - start_time, 2), 
                "transcript_txt": out_txt,
                "transcript_json": out_json
            }
        )
    except HTTPException:
        raise
    except Exception as e:
        print("\n--- ERROR IN TRANSCRIBE ---")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

# ==========================================
# JOB 2: SUMMARIZE
# ==========================================
@app.post("/api/v1/summarize")
async def summarize_audio(req: SummarizeRequest):
    try:
        # 1. Verify token and get secure user ID
        user_id = verify_google_token(req.google_token)

        user_dir = os.path.join(BASE_DIR, user_id)
        out_txt = os.path.join(user_dir, f"{req.file_name}.txt")
        
        if not os.path.exists(out_txt):
            raise HTTPException(status_code=404, detail="Transcript not found. Run transcription first.")

        print(f"\nSummarizing {req.file_name} using {req.provider}...")
        llm = make_provider(req.provider, model=req.model, api_key=req.api_key)
        transcript = load_transcript(out_txt)
        chunk_summaries, final_summary, json_summary = summarize_pipeline(llm, transcript)

        save_results(req.file_name, user_dir, chunk_summaries, final_summary, json_summary)

        return JSONResponse(
            status_code=200,
            content={
                "message": "Summary complete",
                "file_name": req.file_name,
                "summary": final_summary
            }
        )
    except HTTPException:
        raise
    except Exception as e:
        print("\n--- ERROR IN SUMMARIZE ---")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

# ==========================================
# JOB 3: VISUALIZE
# ==========================================
@app.post("/api/v1/visualize")
async def visualize_audio(req: VisualizeRequest):
    try:
        # 1. Verify token and get secure user ID
        user_id = verify_google_token(req.google_token)

        user_dir = os.path.join(BASE_DIR, user_id)
        out_json = os.path.join(user_dir, f"{req.file_name}.json")
        out_img = os.path.join(user_dir, f"{req.file_name}.png")

        if not os.path.exists(out_json):
            raise HTTPException(status_code=404, detail="JSON Transcript not found.")

        print(f"\nMaking visualized conversation for {req.file_name}...")
        data = load_transcript(out_json) 
        extracted = extract_records(data)
        generate_timeline(extracted, out_img)

        return JSONResponse(
            status_code=200,
            content={
                "message": "Visualization complete",
                "file_name": req.file_name,
                "timeline_image": out_img
            }
        )
    except HTTPException:
        raise
    except Exception as e:
        print("\n--- ERROR IN VISUALIZE ---")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))