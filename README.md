# Multi-Agent SQL Query Generator

## Overview
A multi-agent system that converts natural language questions into optimized, validated SQL queries. Built with 4 specialized AI agents that collaborate through a coordinator pipeline.

## Architecture

```
User Question + Database Schema
            |
    [Schema Analyzer Agent]  --> Extracts tables, columns, relationships
            |
    [Query Builder Agent]    --> Generates SQL from natural language
            |
    [Validator Agent]        --> Checks syntax, safety, schema alignment
            |  (retry loop if issues found --> back to Query Builder)
            |
    [Explainer Agent]        --> Breaks down SQL into human-readable parts
            |
    Final SQL + Validation Report + Explanation
```

## Agents

| Agent | Role | Input | Output |
|-------|------|-------|--------|
| Schema Analyzer | Parses DDL schema | Raw SQL DDL | JSON with tables, columns, relationships |
| Query Builder | NL to SQL conversion | Question + schema context | SQL query |
| Validator | Safety and correctness | SQL + schema + original question | Validation report + corrected SQL |
| Explainer | SQL education | SQL + original question | Clause-by-clause breakdown |

## Key Features
- **Multi-Agent Pipeline**: 4 specialized agents with distinct responsibilities
- **Retry Loop**: Validator sends feedback to Query Builder for self-correction (max 2 retries)
- **Safety Validation**: Blocks destructive operations (DROP, DELETE, TRUNCATE) unless explicitly requested
- **Schema Awareness**: Agents understand table relationships and data types
- **Query Explanation**: Educational breakdown of generated SQL
- **Agent Trace Log**: Shows the full pipeline execution for transparency

## Setup & Run

### Prerequisites
- Python 3.10+
- Ollama installed and running locally
- llama3.2 model pulled (`ollama pull llama3.2`)

### Installation
```bash
pip install -r requirements.txt
```

### Running
```bash
python app.py
```
Then open http://localhost:3000 in your browser.

## Interview Talking Points

### Q: Why multi-agent instead of a single agent?
A: Separation of concerns. Each agent has a focused system prompt and a single responsibility. This makes the system more reliable, debuggable, and extensible. Adding a new capability (e.g., query optimization) means adding a new agent without modifying existing ones.

### Q: What is the retry loop?
A: The Validator checks the generated SQL. If it finds issues, it sends feedback to the Query Builder, which regenerates the query. This loop runs up to 2 times. This is an example of autonomous error correction — a key agentic behavior.

### Q: How does safety work?
A: The Validator Agent has a safety check that flags destructive SQL operations (DROP, DELETE, TRUNCATE, ALTER). If the user didn't explicitly request these, the query is flagged as unsafe. This is critical for production use.

### Q: What makes this different from ChatGPT generating SQL?
A: Three things: (1) Schema-aware generation — the agent understands your specific database structure, (2) Validation layer — every query is checked before being shown, (3) Explainability — the system teaches users how the query works, not just gives an answer.

## Project Structure
```
sql-agent/
├── app.py              # Flask web server + API endpoints
├── agents.py           # Multi-agent pipeline (core logic)
├── requirements.txt    # Python dependencies
├── README.md           # This file
├── static/
│   ├── style.css       # UI styling
│   └── script.js       # Frontend logic + sample schemas
└── templates/
    └── index.html      # Web UI
```
