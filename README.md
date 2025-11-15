## Quick start
```bash
python -m venv .venv && source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py

#ace app
uvicorn ace:app --reload --port 8000
http://127.0.0.1:8000/ace/health?host=hoatname&port=4415
```
Open http://localhost:5000

