# TravelBuddy AI

An open-source AI travel planner that turns natural-language trip requests into practical plans with flight suggestions, hotel ideas, and a day-by-day itinerary.

The application uses LangGraph to coordinate multiple AI agents, FastAPI for the backend API, and React (Vite) for the web interface.

## Features

- Multi-agent travel planning with LangGraph
- Flight research through AviationStack
- Hotel and destination research through Tavily
- Day-by-day itinerary generation with Groq
- Conversation state persistence with PostgreSQL
- React (Vite) frontend with tabbed plan views, Markdown rendering, copy, and PDF export
- FastAPI backend serving the API and production React build
- Multi-stage Docker build bundling the React frontend and FastAPI server

## Tech Stack

| Area | Technology |
|---|---|
| Language | Python 3.11, JavaScript (ES Modules) |
| Backend | FastAPI, Uvicorn |
| AI workflow | LangGraph, LangChain |
| LLM | Groq |
| Database | PostgreSQL |
| Flight data | AviationStack |
| Web research | Tavily |
| Frontend | React 19, Vite |

## Project Structure

```text
TravelBuddy-AI/
├── app.py               # FastAPI application entry point & static SPA server
├── backend.py           # LangGraph travel workflow
├── requirements.txt     # Python dependencies
├── Dockerfile           # Multi-stage Docker build (React + FastAPI)
├── frontend/            # React + Vite frontend application
│   ├── index.html
│   ├── package.json
│   ├── vite.config.js
│   ├── public/
│   └── src/
├── tools/               # Flight and Tavily integrations
└── test/                # Integration test scripts
```

## Prerequisites

Install the following before setup:

- Python 3.11
- Node.js 20+ and npm (for building/running the React frontend)
- Conda, or Python's built-in `venv`
- PostgreSQL with a valid database connection URL
- API keys for Groq, Tavily, and AviationStack

## Installation

### 1. Create and activate a virtual environment

Using Conda:

```bash
conda create -n travel python=3.11 -y
conda activate travel
```

Or using Python's built-in virtual environment:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

On Windows, activate the environment with:

```bash
.venv\Scripts\activate
```

### 2. Install backend dependencies

```bash
pip install -r requirements.txt
```

### 3. Install frontend dependencies

```bash
cd frontend
npm install
cd ..
```

### 4. Configure environment variables

Create a `.env` file in the project root:

```env
DATABASE_URL=postgresql://user:password@host:5432/database
GROQ_API_KEY=your_groq_api_key
TAVILY_API_KEY=your_tavily_api_key
AVIATIONSTACK_API_KEY=your_aviationstack_api_key
DEFAULT_ORIGIN_IATA=DAC

# Optional CORS origins (comma-separated)
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173

# Optional LangSmith tracing
LANGSMITH_API_KEY=your_langsmith_api_key
LANGSMITH_PROJECT=TravelBuddy-AI
LANGSMITH_TRACING=true
LANGSMITH_ENDPOINT=https://api.smith.langchain.com
```

Environment variable notes:

- `DATABASE_URL` is required for the PostgreSQL LangGraph checkpointer.
- `GROQ_API_KEY`, `TAVILY_API_KEY`, and `AVIATIONSTACK_API_KEY` are required for live planning results.
- `DEFAULT_ORIGIN_IATA` defaults to `DAC` when a request omits the origin.
- LangSmith variables are optional. Tracing is enabled automatically when an API key is provided.

Do not commit the `.env` file or real API keys.

## Running the Application

### Option A: Development Mode (Hot Reload)

Run the FastAPI backend in one terminal:

```bash
python app.py
```

Run the React Vite dev server in another terminal:

```bash
cd frontend
npm run dev
```

Open:

- React Dev UI: [http://localhost:5173](http://localhost:5173) (proxies `/api` and `/health` to `http://127.0.0.1:8000`)
- Backend API / Health check: [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health)

### Option B: Single-Server Mode (Built React served by FastAPI)

Build the React app first:

```bash
cd frontend
npm run build
cd ..
```

Start FastAPI:

```bash
python app.py
```

Open:

- Web interface: [http://127.0.0.1:8000](http://127.0.0.1:8000)
- Health check: [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health)

### Option C: Docker

The `Dockerfile` uses a multi-stage build to compile the React frontend and bundle it with the FastAPI backend:

```bash
docker build -t travelbuddy-ai .
docker run --env-file .env -p 8000:8000 travelbuddy-ai
```

## API Usage

### Health check

```bash
curl http://127.0.0.1:8000/health
```

### Create a travel plan

```bash
curl -X POST http://127.0.0.1:8000/api/travel \
  -H "Content-Type: application/json" \
  -d '{"message":"Plan a 3-day trip to Tokyo from Dhaka with a $1200 budget"}'
```

Optional `thread_id` value:

```json
{
  "message": "Add more budget-friendly activities",
  "thread_id": "my-trip-thread"
}
```

## How It Works

1. The user submits a travel request from the React interface.
2. The flight agent finds route and live flight information.
3. The hotel agent searches for accommodation and destination suggestions.
4. The itinerary agent creates a structured day-by-day plan.
5. The final agent combines the results into a polished response.
6. PostgreSQL stores graph state for the configured thread.

## Troubleshooting

### `ModuleNotFoundError`

Install dependencies inside the active environment:

```bash
python -m pip install -r requirements.txt
```

### `Frontend build not found`

Build the frontend before opening `http://127.0.0.1:8000`:

```bash
cd frontend && npm install && npm run build
```

### `DATABASE_URL is missing`

Add `DATABASE_URL` to `.env`, or confirm the shell has loaded the file from the project root.

### `GROQ_API_KEY is missing`

Add `GROQ_API_KEY` to `.env`, then restart the server.

### Port 8000 is already in use

Stop the existing process or update the host and port in `app.py`.

## Contributing

1. Fork the repository.
2. Create a feature branch.
3. Make your changes.
4. Run relevant tests.
5. Open a pull request.
