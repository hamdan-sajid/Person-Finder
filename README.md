# Valid Person Finder

An intelligence-gathering tool that discovers who holds a specific role at a company using free public data sources. Features a **CrewAI multi-agent pipeline** for full bonus credit.

---

## Architecture

```
valid-person-finder/
├── backend/
│   ├── app.py              # Flask REST API (all endpoints)
│   ├── searcher.py         # Core search & extraction engine (no-LLM baseline)
│   ├── crewai_agents.py    # ★ CrewAI multi-agent pipeline (BONUS)
│   └── batch_process.py    # CLI batch processor for Excel file
├── frontend/
│   ├── index.html          # Full UI (connects to Flask backend)
│   └── demo.html           # Standalone demo (no backend needed)
├── .env.example
├── requirements.txt
└── README.md
```

---

## CrewAI Multi-Agent Pipeline (Bonus)

### Three Specialized Agents

**1. ResearcherAgent** (`Senior Intelligence Researcher`)
- Generates 2-3 query variants with designation alias expansion (CEO → Chief Executive Officer)
- Calls `duckduckgo_search` tool, `fetch_webpage` tool, and `extract_person_name` tool
- **Autonomously refines queries** if initial results are weak — up to 5 iterations
- Uses `max_iter=5` to allow self-correction loops

**2. ValidatorAgent** (`Cross-Source Validator`)
- Takes the name found by the Researcher
- Runs an independent verification search: `"[FirstName LastName]" "[Company]"`
- Checks if a **second source** confirms the name + role connection
- Assigns a `confidence_score` (0.0–1.0) based on source authority and corroboration
- Sets `validation_status`: `confirmed` / `unconfirmed` / `not_found`

**3. ReporterAgent** (`Intelligence Reporter`)
- Receives outputs from both agents via `context=[...]`
- Compiles final structured JSON with all required fields
- Never invents data — sets null if information is missing

### Agent Tools (CrewAI `BaseTool` subclasses)

| Tool | Description |
|------|-------------|
| `DuckDuckGoSearchTool` | Searches DuckDuckGo (no API key needed) with rate limiting |
| `FetchPageTool` | Fetches and parses webpage text via BeautifulSoup |
| `NameExtractorTool` | Regex + anchor-based name extraction from text |

### CrewAI Process
```
Process.sequential: Researcher → Validator → Reporter
```
Each agent receives the previous agent's output via `context=[task]`.

---

## Setup

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Environment Variables

```bash
cp .env.example .env
```

Edit `.env`:
```env
# Required for CrewAI agentic mode (choose one):
ANTHROPIC_API_KEY=sk-ant-...       # Claude Haiku (recommended — fast & cheap)
# OR
OPENAI_API_KEY=sk-...              # GPT-3.5-turbo fallback

# Optional: Brave Search API (2,000 free queries/month)
BRAVE_API_KEY=your_key_here
```

> **Note:** The basic pipeline (`/api/search`) works with **zero API keys** using DuckDuckGo.
> CrewAI agentic mode (`/api/search/agentic`) requires an LLM API key.

### 3. Run the Backend

```bash
cd backend
python app.py
# → http://localhost:5000
```

### 4. Open the Frontend

Open `frontend/index.html` in your browser.
Toggle **"Use CrewAI Agentic Mode"** to switch between basic and agentic pipelines.

---

## API Endpoints

| Method | Endpoint | Mode | Description |
|--------|----------|------|-------------|
| POST | `/api/search` | Basic | Single lookup, no LLM needed |
| POST | `/api/search/agentic` | **CrewAI** | Single lookup with 3-agent pipeline |
| POST | `/api/batch` | Basic | Batch process Test_data.xlsx |
| POST | `/api/batch/agentic` | **CrewAI** | Batch with CrewAI pipeline |
| GET | `/api/health` | — | Health + LLM availability check |

### POST /api/search/agentic

**Request:**
```json
{ "company": "Facebook", "designation": "CEO" }
```

**Response:**
```json
{
  "first_name": "Mark",
  "last_name": "Zuckerberg",
  "title": "CEO",
  "company": "Facebook",
  "source_url": "https://linkedin.com/in/zuck",
  "second_source_url": "https://en.wikipedia.org/wiki/Mark_Zuckerberg",
  "confidence_score": 0.92,
  "confidence_label": "HIGH",
  "validation_status": "confirmed",
  "status": "found",
  "mode": "crewai_agentic"
}
```

---

## Batch Processing (CLI)

```bash
cd backend
python batch_process.py /path/to/Test_data.xlsx
# Outputs: results.json + results_filled.xlsx
```

---

## How the CrewAI Pipeline Decides to Refine

The `ResearcherAgent` is prompted with:
> *"If still no name found after 2 queries, AUTONOMOUSLY generate a refined query (e.g., try different phrasing, add 'full name', use alias designation) and retry. You have up to 5 attempts total."*

Combined with `max_iter=5`, the agent will:
1. Try the pre-generated queries first
2. If snippet extraction fails → fetch the actual webpage
3. If still no name → rephrase query with different designation alias
4. Continue until name found or attempts exhausted

---

## Confidence Score Logic

| Score | Label | Condition |
|-------|-------|-----------|
| 0.85–0.99 | HIGH | Confirmed on 2+ authoritative sources (LinkedIn, Wikipedia, major news) |
| 0.65–0.84 | HIGH | Found on one strong source OR confirmed on two minor sources |
| 0.45–0.64 | MEDIUM | Single low-authority source, or weak designation match |
| 0.00–0.44 | LOW | Cannot be verified or name not found |

---

## Demo Video

📹 [Add YouTube/Drive link after recording]

---

## Required Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `ANTHROPIC_API_KEY` | For agentic mode | Claude API key |
| `OPENAI_API_KEY` | For agentic mode (alt) | OpenAI fallback |
| `BRAVE_API_KEY` | Optional | Brave Search (2k free/month) |

All keys must be in `.env` — **never hardcoded**.
