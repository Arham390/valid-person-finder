# Valid Person Finder

> An AI-powered intelligence-gathering tool that discovers the **first and last name** of the person holding a given role at any company — using only free, publicly available sources.

---

## Overview

Enter a **company name** and **designation** (e.g. `Facebook` + `CEO`), and the tool:

1. **Builds smart search queries** with designation alias expansion (`CEO` → `Chief Executive Officer`) and produces 3 query variations.
2. **Searches two engines** — DuckDuckGo (no key) and Brave Search (free tier) — with rate limiting and auto-retry.
3. **Extracts name candidates** via regex patterns, spaCy NER, and BeautifulSoup live page fetching (JSON-LD, `<title>`, headings).
4. **Cross-validates** across independent source URLs and assigns a confidence score.
5. **Returns** a structured JSON response with first name, last name, title, source URL, source type, and confidence.

### Agentic Architecture (CrewAI)

The pipeline runs as a formal **CrewAI multi-agent system**:

| Agent | Role |
|---|---|
| 🔍 **Researcher** | Builds queries, fetches results, extracts candidates — auto-refines if weak |
| ✅ **Validator** | Scores candidates by source credibility & cross-source corroboration |
| 📋 **Reporter** | Formats the final structured JSON response |

---

## Project Structure

```
demo/
├── backend/
│   ├── main.py              # FastAPI app — POST /find-person, GET /health
│   ├── pipeline.py          # Orchestrator — routes through CrewAI or fallback
│   ├── query_builder.py     # Designation alias expansion + query generation
│   ├── searcher.py          # DuckDuckGo + Brave Search integration
│   ├── extractor.py         # Regex / spaCy / BeautifulSoup name extraction
│   ├── confidence.py        # Multi-factor confidence scoring
│   ├── models.py            # Pydantic data models
│   ├── requirements.txt
│   └── agents/
│       ├── crewai_pipeline.py  # CrewAI Agent/Crew/Task definitions
│       ├── researcher.py       # Fallback Researcher agent
│       ├── validator.py        # Fallback Validator agent
│       └── reporter.py         # Fallback Reporter agent
├── frontend/
│   ├── index.html           # UI — company + designation form
│   ├── app.js               # Fetch API + result rendering
│   └── style.css
├── .env.example             # Template for required environment variables
├── Task V2.pdf
└── Test data.xlsx
```

---

## Prerequisites

- **Python 3.10+**
- **pip**
- A free [Brave Search API key](https://brave.com/search/api/) *(optional — DuckDuckGo works without any key)*

---

## Environment Variables

Copy `.env.example` to `.env` and fill in your values:

```bash
cp .env.example .env
```

| Variable | Required | Description |
|---|---|---|
| `BRAVE_API_KEY` | Optional | Brave Search API key — 2,000 free queries/month |

> **Never hardcode secrets.** `.env` is listed in `.gitignore`.

---

## Installation

```bash
# 1. Clone the repository
git clone https://github.com/<your-username>/valid-person-finder.git
cd valid-person-finder

# 2. Create and activate a virtual environment
python -m venv venv
# Windows
venv\Scripts\activate
# macOS/Linux
source venv/bin/activate

# 3. Install dependencies
pip install -r backend/requirements.txt

# 4. Download the spaCy language model
python -m spacy download en_core_web_sm
```

---

## Running Locally

```bash
# From the repo root
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

Then open your browser:

| URL | Description |
|---|---|
| `http://localhost:8000/app` | Frontend UI |
| `http://localhost:8000/health` | API health check |
| `http://localhost:8000/docs` | Interactive Swagger docs |

### Example API call

```bash
curl -X POST http://localhost:8000/find-person \
  -H "Content-Type: application/json" \
  -d '{"company": "Facebook", "designation": "CEO"}'
```

**Response:**
```json
{
  "success": true,
  "data": {
    "first_name": "Mark",
    "last_name": "Zuckerberg",
    "full_name": "Mark Zuckerberg",
    "title": "CEO",
    "source_url": "https://en.wikipedia.org/wiki/Mark_Zuckerberg",
    "source_type": "wikipedia",
    "confidence": 0.87,
    "all_sources": ["https://...", "https://..."],
    "agent_log": ["[CrewAI Researcher] ...", "..."]
  },
  "error": null
}
```

---

## Demo Video

📹 **[Watch the demo on YouTube / Google Drive](_INSERT_LINK_HERE_)**

The video covers:
- Running the tool end-to-end with the provided test data
- The search + extraction + confidence flow
- A brief walkthrough of the code structure and agent architecture

---

## Test Data

Sample companies and designations are provided in **`Test data.xlsx`**. Use these to validate the tool during the demo.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend API | FastAPI + Uvicorn |
| Agentic framework | **CrewAI** (Researcher / Validator / Reporter agents) |
| Search engines | DuckDuckGo (`duckduckgo-search`) · Brave Search REST API |
| Name extraction | Regex · spaCy (`en_core_web_sm`) · BeautifulSoup |
| Frontend | Plain HTML / JavaScript / CSS |
| Config | python-dotenv · Pydantic v2 |

---

## Notes

- LinkedIn URLs are **skipped for live fetching** (blocked), but LinkedIn-indexed snippets are still used.
- Results are cross-validated from **at least two search sources** (DDG + Brave).
- API keys are loaded from `.env` and **never hardcoded**.
