# NewsFeed — Personalized News Feed

A full-stack personalized news feed app built with React Native, FastAPI, TensorFlow, and Firebase.

## Project Structure

```
newsfeeder/
├── frontend/          # React Native (Expo) — iOS / Android / PWA
├── backend/           # FastAPI + ML recommendation engine
│   ├── api/           # REST endpoints
│   ├── ml/            # TF models, recommendation engine
│   └── jobs/          # Celery background jobs
└── docker-compose.yml
```

## Quick Start

### Backend
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

### Frontend
```bash
cd frontend
npm install
npx expo start
```

### Background Jobs
```bash
cd backend
celery -A jobs.precompute_feeds worker --loglevel=info
```

## Tech Stack
- **Frontend**: React Native (Expo), TypeScript
- **Backend**: Python 3.11, FastAPI
- **ML**: TensorFlow 2.x, scikit-learn
- **Database**: Firebase Firestore + Realtime DB
- **Cache**: Redis
- **Queue**: Celery + Redis broker
