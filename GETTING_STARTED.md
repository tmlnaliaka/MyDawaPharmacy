# PharmForYou - Digital Pharmacy Platform
This project contains a professionally designed digital pharmacy application with HIPAA-compliant prescription workflow.

## Quick Start

### Backend Setup
```bash
cd backend
python -m venv venv
.\venv\Scripts\activate  # Windows or source venv/bin/activate on Linux/Mac
pip install -r requirements.txt
uvicorn app.main:app --reload
```

### Access
- Frontend: Open `frontend/pages/index.html` in your browser
- API Docs: http://localhost:8000/docs
- Pharmacist Dashboard: `frontend/pages/dashboard.html`

## Features
- Customer catalog browsing (OTC & POM)
- Secure prescription upload workflow
- Pharmacist verification dashboard
- Real-time inventory management
- Audit logging for compliance