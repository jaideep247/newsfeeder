import firebase_admin
from firebase_admin import credentials
from core.config import settings


def init_firebase() -> None:
    if firebase_admin._apps:
        return
    cred = credentials.Certificate(settings.firebase_credentials)
    firebase_admin.initialize_app(cred)
