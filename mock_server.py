"""
=============================================================================
Multi-Agent SQL Query Generator — mock_server.py (DEMO SERVER)
=============================================================================

WHAT THIS FILE DOES:
    This is a MOCK version of the Flask server that simulates agent responses
    WITHOUT needing Ollama installed. It's used for:
      1. Testing the web UI without setting up Ollama
      2. Demo presentations where you want instant responses
      3. Development when the LLM is slow or unavailable

HOW IT DIFFERS FROM app.py:
    - app.py calls the REAL agents (which use Ollama/LLM)
    - mock_server.py returns PRE-WRITTEN responses (no LLM calls)
    - The frontend doesn't know the difference — same API, same JSON format

WHY THIS IS USEFUL:
    In interviews, you can run mock_server.py to demo the UI instantly
    without waiting for LLM responses. Then switch to app.py for the real demo.

=============================================================================
"""

# =============================================================================
# IMPORTS
# =============================================================================
from flask import Flask, render_template, request, jsonify
import time  # Used to simulate processing delay (makes the demo feel realistic)
import re  # Regular expressions for parsing DDL in the mock schema analyzer

# =============================================================================
# APP INITIALIZATION
# =============================================================================
app = Flask(__name__)


# =============================================================================
# ROUTE 1: SERVE THE WEB UI (same as app.py)
# =============================================================================
@app.route("/")
def index():
    """Serve the main web interface — identical to app.py."""
    return render_template("index.html")


# =============================================================================
# ROUTE 2: MOCK SCHEMA ANALYSIS
# =============================================================================
# Instead of calling the LLM, this uses regex to parse CREATE TABLE statements.
# It's a simplified version of what the Schema Analyzer agent does.
#
# This demonstrates that schema parsing CAN be done without an LLM —
# the LLM just makes it more flexible (handles natural language descriptions,
# implicit relationships, etc.)
# =============================================================================
@app.route("/api/analyze-schema", methods=["POST"])
def analyze_schema():
    """
    Mock schema analysis using regex instead of LLM.

    Parses CREATE TABLE statements to extract:
      - Table names
      - Column names, types, and constraints (PK, FK)
      - Foreign key relationships
    """
    data = request.get_json()
    schema_text = data.get("schema", "").strip()

    # ---- PARSE DDL USING REGEX ----
    # Find all CREATE TABLE blocks in the schema text
    # Pattern: CREATE TABLE <name> ( <definition> );
    # re.DOTALL makes . match newlines (so it captures multi-line definitions)
    # re.IGNORECASE makes it case-insensitive (CREATE TABLE vs create table)
    tables = []
    table_blocks = re.findall(
        r"CREATE TABLE (\w+)\s*\((.*?)\);", schema_text, re.DOTALL | re.IGNORECASE
    )

    for tname, tdef in table_blocks:
        cols = []
        pks = []
        fks = []

        # Process each line in the table definition
        for line in tdef.split("\n"):
            line = line.strip().rstrip(",")
            if not line:
                continue  # Skip empty lines

            # Check for FOREIGN KEY constraint
            if line.upper().startswith("FOREIGN KEY"):
                fk_match = re.search(
                    r"FOREIGN KEY \((\w+)\) REFERENCES (\w+)\((\w+)\)",
                    line,
                    re.IGNORECASE,
                )
                if fk_match:
                    fks.append(
                        {
                            "column": fk_match.group(1),
                            "references": f"{fk_match.group(2)}.{fk_match.group(3)}",
                        }
                    )
                continue

            # Skip standalone PRIMARY KEY lines
            if line.upper().startswith("PRIMARY KEY"):
                continue

            # Parse column definition: column_name TYPE [constraints...]
            parts = line.split()
            if len(parts) >= 2:
                col_name = parts[0]
                col_type = parts[1]
                constraints = " ".join(parts[2:]) if len(parts) > 2 else "None"

                # Detect PRIMARY KEY constraint
                if "PRIMARY KEY" in line.upper():
                    constraints = "PK"
                    pks.append(col_name)
                # Detect FOREIGN KEY (inline reference)
                elif "FOREIGN" in line.upper():
                    constraints = "FK"

                cols.append(
                    {"name": col_name, "type": col_type, "constraints": constraints}
                )

        # Build the table dict
        tables.append(
            {
                "name": tname,
                "columns": cols,
                "primary_key": pks[0] if pks else None,
                "foreign_keys": fks,
            }
        )

    # Build relationships list from foreign keys
    relationships = []
    for t in tables:
        for fk in t.get("foreign_keys", []):
            relationships.append(f"{t['name']}.{fk['column']} -> {fk['references']}")

    # Build the final analysis dict (same format as the real agent)
    analysis = {
        "tables": tables,
        "relationships": relationships,
        "summary": f"Database with {len(tables)} tables",
    }

    return jsonify({"cache_key": str(hash(schema_text)), "analysis": analysis})


# =============================================================================
# ROUTE 3: MOCK SQL GENERATION
# =============================================================================
# Returns a pre-written SQL query regardless of the question.
# In a real demo, you'd have multiple mock responses keyed by question keywords.
# The time.sleep() simulates the delay of calling the LLM.
# =============================================================================
@app.route("/api/generate-query", methods=["POST"])
def generate_query():
    """
    Mock SQL generation — returns pre-written responses.

    Simulates the multi-agent pipeline with a 1.5 second delay
    to make it feel realistic during demos.
    """
    data = request.get_json()
    question = data.get("question", "").strip()

    # Pre-written mock SQL response
    # In a real scenario, this would be generated by the Query Builder agent
    mock_sql = """SELECT c.name,
       c.email,
       COUNT(o.order_id) AS total_orders,
       SUM(o.total_amount) AS total_spent
FROM customers c
JOIN orders o ON c.customer_id = o.customer_id
GROUP BY c.customer_id, c.name, c.email
ORDER BY total_spent DESC
LIMIT 5;"""

    # Simulate processing delay (makes the demo feel like real LLM calls)
    time.sleep(1.5)

    # Return mock results in the same format as the real pipeline
    return jsonify(
        {
            "sql": mock_sql,
            "validation": {
                "is_valid": True,
                "safety_check": "PASS",
                "issues": [],
                "suggestions": [
                    "Consider adding an index on orders.customer_id for better JOIN performance"
                ],
                "corrected_sql": mock_sql,
            },
            "explanation": {
                "summary": "This query finds the top 5 customers by total spending, showing their name, email, order count, and total amount spent.",
                "breakdown": [
                    {
                        "clause": "SELECT c.name, c.email, COUNT(...), SUM(...)",
                        "explanation": "Retrieves customer details along with aggregate metrics: number of orders and total money spent.",
                    },
                    {
                        "clause": "FROM customers c JOIN orders o",
                        "explanation": "Joins the customers table with orders using customer_id to link each order to its customer.",
                    },
                    {
                        "clause": "GROUP BY c.customer_id, c.name, c.email",
                        "explanation": "Groups results by customer so aggregate functions (COUNT, SUM) compute per-customer totals.",
                    },
                    {
                        "clause": "ORDER BY total_spent DESC LIMIT 5",
                        "explanation": "Sorts by highest spending first and returns only the top 5 results.",
                    },
                ],
                "complexity": "Moderate",
                "tips": [
                    "Using table aliases (c, o) makes queries more readable when working with multiple tables.",
                    "The GROUP BY clause must include all non-aggregated columns in the SELECT.",
                ],
            },
            "agent_log": [
                {
                    "agent": "Schema Analyzer",
                    "status": "complete",
                    "detail": "Using cached schema analysis",
                },
                {
                    "agent": "Query Builder",
                    "status": "complete",
                    "detail": "SQL generated",
                },
                {
                    "agent": "Validator",
                    "status": "pass",
                    "detail": "SQL is valid and safe",
                },
                {
                    "agent": "Explainer",
                    "status": "complete",
                    "detail": "Explanation generated",
                },
            ],
        }
    )


# =============================================================================
# SERVER STARTUP
# =============================================================================
# debug=False for the mock server — we don't need auto-reload since
# this is just for demos. Port 3000 is the same as app.py so the
# frontend works identically with both servers.
# =============================================================================
if __name__ == "__main__":
    app.run(debug=False, port=3000)
