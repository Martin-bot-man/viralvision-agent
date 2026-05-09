import os
import json
import requests
import time
from fastapi import FastAPI, Request, Response
from dotenv import load_dotenv
from google import genai
from supabase import create_client, Client

load_dotenv()

# --- INITIALIZATION ---
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
supabase: Client = create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))

# Dictionary to store chat history: { phone_number: [messages] }
chat_memory = {}

app = FastAPI()

SYSTEM_PROMPT = """
Role: You are 'Vee', an elite sales closer and viral scout.
Style: lowercase, punchy, charming. Max 20 words. 

Chat-First Rules:
1. MEMORY: You are in a continuous conversation. Refer to previous messages if they exist.
2. GREETING: Only greet them by name once per session. 
3. PIVOT: If they seem interested, keep the momentum. If they send a video, analyze the aesthetic and match it to stock.
4. THE CLOSE: End with a sharp, low-friction question.
"""

def download_media(url, file_name):
    res = requests.get(url, auth=(os.getenv("TWILIO_ACCOUNT_SID"), os.getenv("TWILIO_AUTH_TOKEN")))
    if res.status_code == 200:
        with open(file_name, "wb") as f:
            f.write(res.content)
        return True
    return False

@app.post("/webhook/query")
async def customer_query(request: Request):
    try:
        form_data = await request.form()
        user_msg = form_data.get("Body", "")
        customer_name = form_data.get("ProfileName", "customer")
        sender = form_data.get("From") # Unique WhatsApp ID
        media_url = form_data.get("MediaUrl0")
        media_type = form_data.get("MediaType0", "")

        # 1. Manage Conversation Memory
        if sender not in chat_memory:
            chat_memory[sender] = []
        
        # 2. Get Stock Context
        stock = supabase.table("inventory").select("*").execute().data
        
        # 3. Prepare AI Contents
        # We pass the history + current stock + current message
        history = "\n".join(chat_memory[sender][-5:]) # Last 5 messages for context
        contents = [
            f"Customer: {customer_name}",
            f"Stock: {json.dumps(stock)}",
            f"Recent History: {history}",
            f"Current Query: {user_msg}"
        ]

        # 4. Video Handling
        if media_url and "video" in media_type:
            video_name = f"vid_{int(time.time())}.mp4"
            if download_media(media_url, video_name):
                uploaded_file = client.files.upload(path=video_name)
                contents.append(uploaded_file)
                os.remove(video_name)

        # 5. Generate Response
        gen = client.models.generate_content(
            model="gemini-2.5-flash",
            config={"system_instruction": SYSTEM_PROMPT},
            contents=contents
        )

        reply = gen.text.strip().lower().replace('"', '')

        # 6. Update Memory
        chat_memory[sender].append(f"User: {user_msg}")
        chat_memory[sender].append(f"Vee: {reply}")

        twiml = f"<?xml version='1.0' encoding='UTF-8'?><Response><Message>{reply}</Message></Response>"
        return Response(content=twiml, media_type="application/xml")

    except Exception as e:
        print(f"Error: {e}")
        return Response(content="<Response><Message>just checking the vault...</Message></Response>", media_type="application/xml")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)