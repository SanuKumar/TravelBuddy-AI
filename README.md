# TravelBuddy-AI
A Multi-Agent Travel Planner with LangGraph


## How to run?

1. Create the Virtual Environment

```bash
conda create -n travel python=3.11 -y
```

2. Activate the Environment

```bash
conda activate travel
```

3. Install the requirement

```bash
pip install -r requirements.txt
```

4. Start the application

```bash
python app.py
```

Open `http://127.0.0.1:8000`.

Set the following environment variables in a local `.env` file (do not commit it):

```env
DATABASE_URL=your-postgresql-connection-string
GROQ_API_KEY=your-groq-api-key
LANGSMITH_API_KEY=your-langsmith-api-key
LANGSMITH_PROJECT=your-langsmith-project
LANGSMITH_TRACING=true
```

`LANGSMITH_ENDPOINT` is optional for a custom or self-hosted LangSmith endpoint.
Tracing is enabled by default when a LangSmith API key is configured; set
`LANGSMITH_TRACING=false` to opt out.

<!-- Render -->
<!-- https://dashboard.render.com/d/dpg-dc90oeuc6qcc73aa9fk0-a -->


<!-- https://smith.langchain.com/o/0de9160b-bb87-4889-b831-dfbd81f751e7/a/- -->

<!-- https://dashboard.render.com/d/dpg-dc90oeuc6qcc73aa9fk0-a -->

<!-- https://app.tavily.com/home -->

<!-- https://aviationstack.com/ -->

<!-- https://console.groq.com/playground?model=meta-llama/llama-prompt-guard-2-86m -->