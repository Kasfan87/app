from fastapi import FastAPI, APIRouter, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field
from typing import List, Optional, Dict
import uuid
from datetime import datetime, timezone
import hashlib
from emergentintegrations.llm.chat import LlmChat, UserMessage

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Create the main app without a prefix
app = FastAPI()

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")

# Security
security = HTTPBearer(auto_error=False)

# Models
class User(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    username: str
    email: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class UserCreate(BaseModel):
    username: str
    email: str
    password: str

class UserLogin(BaseModel):
    email: str
    password: str

class Medication(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    dosage: str
    frequency: str
    medication_type: str  # "prescription" or "supplement"
    instructions: Optional[str] = None

class MedicationCreate(BaseModel):
    name: str
    dosage: str
    frequency: str
    medication_type: str
    instructions: Optional[str] = None

class MedicationList(BaseModel):
    user_id: str
    medications: List[Medication]

class MedicationListCreate(BaseModel):
    medications: List[MedicationCreate]

class AnalysisResult(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    medications: List[Medication]
    warnings: List[str]
    timing_recommendations: List[str]
    general_advice: List[str]
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()

def create_token(user_id: str) -> str:
    return f"token_{user_id}"

def verify_token(token: str) -> Optional[str]:
    if token and token.startswith("token_"):
        return token.replace("token_", "")
    return None

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)) -> str:
    if not credentials:
        raise HTTPException(status_code=401, detail="Authorization header missing")
    
    user_id = verify_token(credentials.credentials)
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid token")
    
    user = await db.users.find_one({"id": user_id})
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    
    return user_id

# Auth endpoints
@api_router.post("/auth/register", response_model=Dict[str, str])
async def register(user_data: UserCreate):
    # Check if user exists
    existing_user = await db.users.find_one({"email": user_data.email})
    if existing_user:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    # Create user
    user = User(
        username=user_data.username,
        email=user_data.email
    )
    
    user_dict = user.dict()
    user_dict["password_hash"] = hash_password(user_data.password)
    
    await db.users.insert_one(user_dict)
    
    token = create_token(user.id)
    return {"token": token, "user_id": user.id}

@api_router.post("/auth/login", response_model=Dict[str, str])
async def login(login_data: UserLogin):
    user = await db.users.find_one({
        "email": login_data.email,
        "password_hash": hash_password(login_data.password)
    })
    
    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    token = create_token(user["id"])
    return {"token": token, "user_id": user["id"]}

# Medication endpoints
@api_router.post("/medications/analyze", response_model=AnalysisResult)
async def analyze_medications(medication_list: MedicationListCreate, current_user: str = Depends(get_current_user)):
    try:
        # Convert medication list to analysis format
        medications = [Medication(**med.dict()) for med in medication_list.medications]
        
        # Prepare medication info for AI analysis
        med_info = []
        for med in medications:
            med_info.append(f"- {med.name} ({med.dosage}) - {med.frequency} - Type: {med.medication_type}")
            if med.instructions:
                med_info.append(f"  Instructions: {med.instructions}")
        
        medication_text = "\n".join(med_info)
        
        # Create AI prompt for analysis
        prompt = f"""You are a medication safety expert. Analyze the following medications and supplements for potential interactions, contraindications, and optimal timing.

Medications and Supplements:
{medication_text}

Please provide:
1. WARNINGS: List any potential dangerous interactions, contraindications, or safety concerns
2. TIMING RECOMMENDATIONS: Suggest optimal times to take each medication throughout the day (morning, afternoon, evening, with/without food, etc.)
3. GENERAL ADVICE: Any additional advice for safe and effective use

Format your response as JSON with these exact keys:
{{
    "warnings": ["warning 1", "warning 2"],
    "timing_recommendations": ["timing 1", "timing 2"],
    "general_advice": ["advice 1", "advice 2"]
}}

Be specific and practical. If no interactions are found, state that clearly."""

        # Initialize AI chat
        chat = LlmChat(
            api_key=os.environ.get('EMERGENT_LLM_KEY'),
            session_id=f"med_analysis_{current_user}_{datetime.now().timestamp()}",
            system_message="You are a helpful medical AI assistant specializing in medication safety and drug interactions."
        ).with_model("openai", "gpt-4o")
        
        # Send message to AI
        user_message = UserMessage(text=prompt)
        response = await chat.send_message(user_message)
        
        # Parse AI response
        import json
        try:
            ai_result = json.loads(response)
            warnings = ai_result.get("warnings", [])
            timing_recommendations = ai_result.get("timing_recommendations", [])
            general_advice = ai_result.get("general_advice", [])
        except json.JSONDecodeError:
            # Fallback if JSON parsing fails
            warnings = ["AI analysis temporarily unavailable. Please consult your healthcare provider."]
            timing_recommendations = ["Take medications as prescribed by your doctor."]
            general_advice = ["Always follow your healthcare provider's instructions."]
        
        # Create analysis result
        analysis = AnalysisResult(
            user_id=current_user,
            medications=medications,
            warnings=warnings,
            timing_recommendations=timing_recommendations,
            general_advice=general_advice
        )
        
        # Save to database
        analysis_dict = analysis.dict()
        analysis_dict["created_at"] = analysis_dict["created_at"].isoformat()
        await db.analyses.insert_one(analysis_dict)
        
        return analysis
        
    except Exception as e:
        logging.error(f"Analysis error: {str(e)}")
        raise HTTPException(status_code=500, detail="Analysis failed. Please try again.")

@api_router.get("/medications/history", response_model=List[AnalysisResult])
async def get_analysis_history(current_user: str = Depends(get_current_user)):
    analyses = await db.analyses.find({"user_id": current_user}).sort("created_at", -1).to_list(20)
    
    result = []
    for analysis in analyses:
        if isinstance(analysis.get('created_at'), str):
            analysis['created_at'] = datetime.fromisoformat(analysis['created_at'])
        result.append(AnalysisResult(**analysis))
    
    return result

# Include the router in the main app
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()