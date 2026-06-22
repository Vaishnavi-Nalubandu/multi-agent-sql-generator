"""
=============================================================================
Multi-Agent SQL Query Generator — app.py (FLASK WEB SERVER)
=============================================================================

WHAT THIS FILE DOES:
    This is the web server that connects the frontend (HTML/CSS/JS) to the
    backend (agents.py). It uses Flask — a lightweight Python web framework.

    It provides:
      1. A route to serve the web UI (HTML page)
      2. An API endpoint to analyze database schemas
      3. An API endpoint to generate SQL from natural language questions

HOW THE FRONTEND AND BACKEND COMMUNICATE:
    Frontend (browser)  →  HTTP POST requests  →  Flask API endpoints
    Flask API endpoints  →  JSON responses  →  Frontend (browser)

    This is called a "REST API" pattern. The frontend sends JSON data to
    the backend, and the backend processes it using the agent pipeline
    and returns JSON results.

KEY CONCEPTS FOR INTERVIEWS:
    - REST API: Standard way for frontend and backend to communicate
    - JSON: Data format used for API requests and responses
    - In-memory caching: Schema analysis is cached to avoid re-processing
    - Separation of concerns: Server handles HTTP, agents handle AI logic

=============================================================================
"""

# =============================================================================
# IMPORTS
# =============================================================================
# Flask: The web framework that handles HTTP requests and serves the UI
from flask import Flask, render_template, request, jsonify

# Coordinator: The orchestrator from agents.py that runs the multi-agent pipeline
from agents import Coordinator

# =============================================================================
# APP INITIALIZATION
# =============================================================================
# Create the Flask application instance
# __name__ is a Python special variable that equals "__main__" when this
# file is run directly (python app.py), or the module name when imported.
# Flask uses it to determine the root path for finding templates/static files.
app = Flask(__name__)

# Create a single Coordinator instance that handles all incoming requests.
# This is created once at startup and reused — it holds the 4 agent instances.
# (In production, you might want a pool of coordinators for concurrent requests,
# but for a demo/college project, a single instance is fine.)
coordinator = Coordinator()

# =============================================================================
# IN-MEMORY SCHEMA CACHE
# =============================================================================
# WHY CACHING?
#   When a user loads a schema and asks multiple questions, we don't want
#   to re-analyze the schema every time. Schema analysis is expensive
#   (requires an LLM call). So we cache the analysis result.
#
# HOW IT WORKS:
#   - Key: A hash of the schema text (unique identifier for each schema)
#   - Value: Dict containing the raw schema text and the analysis result
#
# LIMITATION:
#   This is in-memory storage — if the server restarts, the cache is lost.
#   In production, you'd use Redis or a database for persistent caching.
# =============================================================================
_schema_cache = {}


# =============================================================================
# ROUTE 1: SERVE THE WEB UI
# =============================================================================
# @app.route("/") means: when the user visits the root URL (http://localhost:3000/),
# run this function.
#
# render_template("index.html") looks for the file in the "templates/" folder
# and returns it as an HTML response to the browser.
# =============================================================================
@app.route("/")
def index():
    """
    Serve the main web interface.

    Returns:
        HTML page (templates/index.html) rendered in the user's browser.
    """
    return render_template("index.html")


# =============================================================================
# ROUTE 2: ANALYZE SCHEMA (API ENDPOINT)
# =============================================================================
# @app.route("/api/analyze-schema", methods=["POST"]) means:
#   - URL: http://localhost:3000/api/analyze-schema
#   - Method: POST (the frontend sends data TO the server)
#   - The frontend sends JSON: {"schema": "CREATE TABLE ..."}
#   - The server returns JSON: {"cache_key": "...", "analysis": {...}}
#
# FLOW:
#   1. User pastes schema in the UI and clicks "Analyze Schema"
#   2. Frontend sends POST request with schema text
#   3. Server calls SchemaAnalyzerAgent to parse the schema
#   4. Server caches the result and returns it to the frontend
#   5. Frontend displays the parsed tables, columns, relationships
# =============================================================================
@app.route("/api/analyze-schema", methods=["POST"])
def analyze_schema():
    """
    API endpoint: Analyze a database schema using the Schema Analyzer agent.

    Request JSON:
        {"schema": "CREATE TABLE users (id INT PRIMARY KEY, name VARCHAR(100));"}

    Response JSON:
        {
            "cache_key": "123456789",  // Used to reference this analysis later
            "analysis": {
                "tables": [...],
                "relationships": [...],
                "summary": "..."
            }
        }
    """
    # Parse the incoming JSON request body
    # request.get_json() extracts the JSON data sent by the frontend
    data = request.get_json()
    schema_text = data.get("schema", "").strip()

    # Validation: Check that a schema was actually provided
    # If empty, return a 400 Bad Request error with a message
    if not schema_text:
        return jsonify({"error": "No schema provided"}), 400

    # Run the Schema Analyzer agent
    # This calls the LLM to parse the DDL and extract structured information
    analysis = coordinator.schema_analyzer.analyze(schema_text)

    # Cache the analysis result
    # We use Python's hash() function to generate a unique key from the schema text.
    # This way, if the same schema is submitted again, we can reuse the analysis.
    cache_key = str(hash(schema_text))
    _schema_cache[cache_key] = {
        "text": schema_text,
        "analysis": analysis,
    }

    # Return the analysis and cache key to the frontend
    # jsonify() converts the Python dict to a JSON HTTP response
    return jsonify(
        {
            "cache_key": cache_key,
            "analysis": analysis,
        }
    )


# =============================================================================
# ROUTE 3: GENERATE SQL QUERY (API ENDPOINT)
# =============================================================================
# This is the MAIN endpoint. It runs the FULL multi-agent pipeline:
#   Schema Analyzer (or cache) → Query Builder → Validator → Explainer
#
# FLOW:
#   1. User types a question like "Show top 5 customers by spending"
#   2. Frontend sends POST request with question + schema + cache_key
#   3. Server runs the full pipeline via coordinator.process_query()
#   4. Server returns: SQL, validation report, explanation, agent log
#   5. Frontend displays all results in the UI
# =============================================================================
@app.route("/api/generate-query", methods=["POST"])
def generate_query():
    """
    API endpoint: Generate SQL from natural language using the full agent pipeline.

    Request JSON:
        {
            "question": "Show me the top 5 customers by total spending",
            "schema": "CREATE TABLE customers (...); CREATE TABLE orders (...);",
            "cache_key": "123456789"  // From previous /api/analyze-schema call
        }

    Response JSON:
        {
            "sql": "SELECT ... FROM ... LIMIT 5;",
            "validation": {"is_valid": true, "safety_check": "PASS", ...},
            "explanation": {"summary": "...", "breakdown": [...], ...},
            "schema_analysis": {...},
            "agent_log": [{"agent": "...", "status": "...", "detail": "..."}, ...]
        }
    """
    # Parse the incoming JSON request
    data = request.get_json()
    question = data.get("question", "").strip()
    schema_text = data.get("schema", "").strip()
    cache_key = data.get("cache_key", "")

    # Validation: Check that required fields are provided
    if not question:
        return jsonify({"error": "No question provided"}), 400
    if not schema_text:
        return jsonify({"error": "No schema provided"}), 400

    # Check if we have a cached schema analysis for this schema
    # If yes, pass it to the pipeline so it skips the Schema Analyzer step
    schema_analysis = None
    if cache_key and cache_key in _schema_cache:
        schema_analysis = _schema_cache[cache_key]["analysis"]

    # Run the FULL multi-agent pipeline
    # This is the main call — it runs all 4 agents in sequence:
    #   Schema Analyzer → Query Builder → Validator (with retry) → Explainer
    result = coordinator.process_query(question, schema_text, schema_analysis)

    # Return the complete result to the frontend
    return jsonify(result)


# =============================================================================
# SERVER STARTUP
# =============================================================================
# This block runs only when the file is executed directly (python app.py).
# It starts the Flask development server on port 3000.
#
# debug=True enables:
#   - Auto-reload: Server restarts when you change code files
#   - Debug mode: Shows detailed error pages in the browser
#
# IMPORTANT: debug=True should NEVER be used in production.
# It exposes a debugger that allows arbitrary code execution.
# For production, use a WSGI server like gunicorn or waitress.
# =============================================================================
if __name__ == "__main__":
    app.run(debug=True, port=3000)
