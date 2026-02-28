from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, EmailStr
from firebase_admin import firestore
from core.security import hash_password, verify_password, create_access_token

router = APIRouter()


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str
    display_name: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest):
    db = firestore.client()
    # Check duplicate email
    existing = db.collection("users").where("email", "==", body.email).limit(1).stream()
    if any(True for _ in existing):
        raise HTTPException(status_code=409, detail="Email already registered")

    doc_ref = db.collection("users").document()
    doc_ref.set(
        {
            "uid": doc_ref.id,
            "email": body.email,
            "password_hash": hash_password(body.password),
            "display_name": body.display_name,
            "created_at": firestore.SERVER_TIMESTAMP,
            "onboarding_complete": False,
            "cold_start": True,
            "preferences": {
                "topics": [],
                "sources": [],
                "bias_slider": 0.5,
                "novelty_weight": 0.2,
            },
            "embedding_vector": [0.0] * 128,
        }
    )
    token = create_access_token(doc_ref.id)
    return {"token": token, "uid": doc_ref.id}


@router.post("/login")
def login(body: LoginRequest):
    db = firestore.client()
    docs = list(
        db.collection("users").where("email", "==", body.email).limit(1).stream()
    )
    if not docs:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    user = docs[0].to_dict()
    if not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = create_access_token(user["uid"])
    return {"token": token, "uid": user["uid"]}
