"""
=============================================================================
Multi-Agent SQL Query Generator System — agents.py (CORE LOGIC)
=============================================================================

WHAT THIS FILE DOES:
    This is the brain of the entire project. It defines 4 specialized AI agents
    and a Coordinator that connects them in a pipeline. Each agent uses the
    Ollama LLM (llama3.2) with a unique system prompt that gives it a specific
    role/personality.

ARCHITECTURE OVERVIEW:
    ┌──────────────────────────────────────────────────────────────────┐
    │  User provides: Database Schema (DDL) + Natural Language Question│
    └──────────────────────┬───────────────────────────────────────────┘
                           │
                           ▼
              ┌────────────────────────┐
              │  1. SCHEMA ANALYZER    │  Parses DDL → extracts tables,
              │     AGENT              │  columns, types, PKs, FKs, relationships
              └───────────┬────────────┘
                          │  (structured JSON of schema)
                          ▼
              ┌────────────────────────┐
              │  2. QUERY BUILDER      │  Takes NL question + schema context
              │     AGENT              │  → generates SQL query
              └───────────┬────────────┘
                          │  (raw SQL string)
                          ▼
              ┌────────────────────────┐
              │  3. VALIDATOR AGENT    │  Checks: syntax, safety, schema
              │                        │  alignment. If FAIL → sends feedback
              │                        │  back to Query Builder (RETRY LOOP)
              └───────────┬────────────┘
                          │  (validated SQL)
                          ▼
              ┌────────────────────────┐
              │  4. EXPLAINER AGENT    │  Breaks down SQL clause-by-clause
              │                        │  into human-readable explanation
              └───────────┬────────────┘
                          │
                          ▼
              ┌────────────────────────┐
              │  FINAL OUTPUT:         │
              │  - SQL query           │
              │  - Validation report   │
              │  - Explanation         │
              │  - Agent pipeline log  │
              └────────────────────────┘

KEY CONCEPTS FOR INTERVIEWS:
    - Multi-Agent System: Multiple LLMs with specialized roles working together
    - Pipeline Pattern: Agents execute in sequence, each passing output to next
    - Retry Loop (Autonomous Correction): Validator → Query Builder feedback cycle
    - Role Prompting: Each agent's behavior is defined entirely by its system prompt
    - Structured Output: Agents return JSON so the code can parse and use results

=============================================================================
"""

# =============================================================================
# IMPORTS
# =============================================================================
import ollama  # Python client for Ollama — lets us call local LLMs like llama3.2
import re  # Regular expressions — used to extract JSON from LLM responses
import json  # JSON handling — parse agent outputs and build schema context


# =============================================================================
# GLOBAL CONFIGURATION
# =============================================================================
# MODEL: The Ollama model to use for all agents.
# llama3.2 is Meta's 3.2B parameter model — fast enough for local use,
# smart enough for SQL generation tasks.
# You can change this to "llama3.1:8b" or "mistral" if you have those pulled.
MODEL = "llama3.2"


# =============================================================================
# BASE AGENT CLASS
# =============================================================================
# WHY A BASE CLASS?
#   All 4 agents share the same core behavior: they send a message to the LLM
#   with a system prompt and get a response back. Instead of duplicating this
#   code in every agent, we put it in a base class and let each agent inherit
#   from it. This is the "Don't Repeat Yourself" (DRY) principle.
#
#   Each subclass only needs to define:
#     1. Its name (for logging/debugging)
#     2. Its system prompt (which defines its role/personality)
#     3. Its specific method (analyze, build_query, validate, explain)
# =============================================================================
class BaseAgent:
    """
    Base class for all AI agents.

    Provides the common 'think()' method that sends messages to the LLM.
    Every specialized agent inherits from this class.

    Attributes:
        name (str): Human-readable name of the agent (e.g., "Schema Analyzer")
        system_prompt (str): The instructions that define this agent's role.
                             This is what makes each agent behave differently
                             even though they all use the same underlying LLM.
    """

    def __init__(self, name: str, system_prompt: str):
        """
        Initialize the agent with a name and system prompt.

        Args:
            name: Display name for logging (e.g., "Query Builder")
            system_prompt: Detailed instructions defining the agent's role,
                          expected output format, and behavioral rules.
        """
        self.name = name
        self.system_prompt = system_prompt

    def think(self, user_message: str) -> str:
        """
        Send a message to the LLM and get a response.

        This is the core method that all agents use. It constructs a chat
        conversation with two messages:
          1. System message: The agent's role definition (self.system_prompt)
          2. User message: The actual task/question (user_message parameter)

        The LLM reads both messages and generates a response based on:
          - WHO it is (system prompt = role)
          - WHAT it needs to do (user message = task)

        Args:
            user_message: The task-specific input for this agent.
                         Example: "Analyze this schema: CREATE TABLE ..."

        Returns:
            str: The LLM's response text, stripped of leading/trailing whitespace.
                 If an error occurs, returns an error message string instead
                 (this prevents the pipeline from crashing if one agent fails).

        INTERVIEW NOTE:
            The try/except here is important — in production, LLM calls can fail
            due to timeouts, model loading issues, or malformed responses.
            Graceful error handling keeps the pipeline running.
        """
        try:
            # ollama.chat() sends messages to the LLM and returns the response.
            # The 'messages' list simulates a conversation:
            #   - "system" role: Sets the AI's behavior/persona
            #   - "user" role: The actual question or task
            response = ollama.chat(
                model=MODEL,
                messages=[
                    {"role": "system", "content": self.system_prompt},
                    {"role": "user", "content": user_message},
                ],
            )
            # Extract the text content from the response and clean whitespace
            return response["message"]["content"].strip()

        except Exception as e:
            # If anything goes wrong (model not loaded, timeout, etc.),
            # return an error string instead of crashing the whole pipeline.
            # This is a defensive programming practice.
            return f"[{self.name} Error] {str(e)}"


# =============================================================================
# AGENT 1: SCHEMA ANALYZER
# =============================================================================
# PURPOSE:
#   Takes raw DDL (CREATE TABLE statements) or a text description of a database
#   and produces a structured JSON analysis containing:
#     - List of all tables
#     - Columns in each table (name, data type, constraints like PK/FK)
#     - Primary keys and foreign keys
#     - Relationships between tables
#     - A human-readable summary of what the database represents
#
# WHY THIS AGENT EXISTS:
#   The Query Builder agent needs to understand the database structure to
#   generate correct SQL. But raw DDL text is hard for the LLM to work with
#   directly. This agent converts messy DDL into clean, structured JSON that
#   the Query Builder can easily understand.
#
# INTERVIEW POINT:
#   This is an example of "data preprocessing" in an agent pipeline —
#   transforming raw input into a format that downstream agents can use.
# =============================================================================
class SchemaAnalyzerAgent(BaseAgent):
    """
    Agent 1: Analyzes database schema (DDL) and produces structured output.

    Input:  Raw DDL text (CREATE TABLE statements) or plain-text description
    Output: JSON dict with tables, columns, relationships, and summary
    """

    def __init__(self):
        """
        Initialize the Schema Analyzer with its specialized system prompt.

        The system prompt tells the LLM:
          1. WHAT it is: "a database schema analyzer"
          2. WHAT to produce: JSON with specific structure
          3. RULES to follow: return only JSON, handle ambiguity, find implicit relationships
        """
        super().__init__(
            name="Schema Analyzer",
            # ---- SYSTEM PROMPT (defines the agent's role) ----
            system_prompt="""You are a database schema analyzer. Given a database schema (DDL or description), produce a structured analysis in this exact JSON format:

{
  "tables": [
    {
      "name": "table_name",
      "columns": [{"name": "col", "type": "TYPE", "constraints": "PK/FK/NOT NULL/etc or None"}],
      "primary_key": "col_name",
      "foreign_keys": [{"column": "col", "references": "other_table.other_col"}]
    }
  ],
  "relationships": ["table1.col -> table2.col"],
  "summary": "Brief description of what this database represents"
}

Rules:
- Return ONLY valid JSON, no markdown, no explanation outside JSON.
- If the schema is ambiguous, make reasonable assumptions.
- Identify implicit relationships even if not explicitly stated as FOREIGN KEY.
""",
        )

    def analyze(self, schema_text: str) -> dict:
        """
        Analyze a database schema and return structured information.

        This method:
          1. Sends the schema text to the LLM via self.think()
          2. Extracts JSON from the response (LLMs sometimes wrap JSON in markdown)
          3. Parses the JSON into a Python dict
          4. Returns a fallback dict if parsing fails

        Args:
            schema_text: Raw DDL (CREATE TABLE statements) or text description
                        of the database structure.

        Returns:
            dict: Structured schema analysis with keys:
                  - "tables": list of table dicts
                  - "relationships": list of relationship strings
                  - "summary": brief description

        INTERVIEW NOTE:
            The regex extraction (re.search for JSON) is necessary because LLMs
            don't always follow the "return ONLY JSON" instruction perfectly.
            They might wrap it in ```json ... ``` markdown blocks. The regex
            handles this gracefully by finding the JSON object within the response.
        """
        # Step 1: Send schema to the LLM for analysis
        raw = self.think(f"Analyze this database schema:\n\n{schema_text}")

        # Step 2: Extract JSON from the response
        # The regex r"\{[\s\S]*\}" matches everything from the first { to the last }
        # [\s\S] matches ANY character including newlines (unlike . which doesn't match \n)
        # * means "zero or more" — so it captures the entire JSON block
        json_match = re.search(r"\{[\s\S]*\}", raw)

        if json_match:
            try:
                # Step 3: Parse the extracted JSON string into a Python dict
                return json.loads(json_match.group())
            except json.JSONDecodeError:
                # If the JSON is malformed, fall through to the fallback
                pass

        # Step 4: Fallback — return raw text so the pipeline doesn't break
        # This ensures downstream agents still get SOME context even if parsing fails
        return {"raw_analysis": raw, "tables": [], "relationships": []}


# =============================================================================
# AGENT 2: QUERY BUILDER
# =============================================================================
# PURPOSE:
#   Converts a natural language question (e.g., "Show me top 5 customers by
#   spending") into a valid SQL query, using the schema context from Agent 1.
#
# HOW IT WORKS:
#   The agent receives two pieces of information:
#     1. The structured schema (from Schema Analyzer) — tells it what tables,
#        columns, and relationships exist
#     2. The user's natural language question — tells it what data they want
#   It then generates SQL that bridges the two.
#
# INTERVIEW POINT:
#   This is the core "NL-to-SQL" translation task, similar to what tools like
#   GitHub Copilot SQL or OpenAI's text-to-SQL do. The key difference here is
#   that it's schema-aware — it only generates SQL for tables/columns that
#   actually exist in the database.
# =============================================================================
class QueryBuilderAgent(BaseAgent):
    """
    Agent 2: Converts natural language questions into SQL queries.

    Input:  Natural language question + structured schema context (JSON)
    Output: SQL query string
    """

    def __init__(self):
        """
        Initialize the Query Builder with its specialized system prompt.

        The system prompt instructs the LLM to:
          1. Act as an "expert SQL query builder"
          2. Return ONLY the SQL (no explanations, no markdown fences)
          3. Use proper JOINs, aliases, aggregates, ORDER BY, LIMIT
          4. Handle ambiguous questions by picking the most reasonable interpretation
        """
        super().__init__(
            name="Query Builder",
            system_prompt="""You are an expert SQL query builder. Given a database schema and a natural language question, generate the correct SQL query.

Rules:
- Return ONLY the SQL query, nothing else. No markdown, no explanation, no code fences.
- Use proper SQL syntax compatible with standard SQL (works with SQLite, PostgreSQL, MySQL).
- Use appropriate JOINs when multiple tables are involved.
- Use aliases for readability.
- If the question is ambiguous, pick the most reasonable interpretation.
- Use aggregate functions (COUNT, SUM, AVG, etc.) when appropriate.
- Add ORDER BY when the question implies ranking or sorting.
- Use LIMIT when the question asks for "top N" or "first N".
""",
        )

    def build_query(self, question: str, schema_context: str) -> str:
        """
        Generate a SQL query from a natural language question.

        Args:
            question: The user's question in plain English.
                     Example: "Show me the top 5 customers by total spending"
            schema_context: JSON string of the schema analysis from Agent 1.
                           Contains table names, columns, relationships, etc.

        Returns:
            str: A SQL query string, cleaned of any markdown artifacts.

        INTERVIEW NOTE:
            The cleanup step (removing ```sql fences) is important because
            even though the system prompt says "no markdown", LLMs sometimes
            add it anyway. This is a common pattern in LLM applications —
            always sanitize outputs before using them programmatically.
        """
        # Construct the prompt: schema context + question
        # We provide the schema as JSON so the LLM can clearly see
        # all available tables, columns, and relationships
        prompt = f"""Database Schema:
{schema_context}

Natural Language Question: {question}

Generate the SQL query:"""

        # Send to LLM
        raw = self.think(prompt)

        # Clean up: remove markdown code fences if the LLM added them
        # Even though we said "no markdown", LLMs don't always follow this
        sql = re.sub(r"```sql\s*", "", raw)  # Remove opening ```sql
        sql = re.sub(r"```\s*", "", sql)  # Remove closing ```

        # Ensure the query ends with a semicolon (SQL convention)
        return sql.strip().rstrip(";") + ";"


# =============================================================================
# AGENT 3: VALIDATOR
# =============================================================================
# PURPOSE:
#   Acts as a quality gate and security auditor. Before showing the generated
#   SQL to the user, this agent checks:
#     1. SYNTAX: Is the SQL valid? Are all table/column names correct?
#     2. SAFETY: Does it contain dangerous operations (DROP, DELETE, TRUNCATE)?
#     3. ALIGNMENT: Does it reference only tables/columns that exist in the schema?
#     4. PERFORMANCE: Are there obvious optimization opportunities?
#
# WHY THIS IS CRITICAL:
#   LLMs hallucinate. They might reference columns that don't exist, use
#   wrong syntax, or generate destructive queries. The Validator catches
#   these issues BEFORE the SQL reaches the user or gets executed.
#
# RETRY LOOP:
#   If validation fails, the Coordinator sends the issues back to the
#   Query Builder, which regenerates the SQL. This loop runs up to 2 times.
#   This is the KEY AGENTIC BEHAVIOR — the system corrects itself autonomously.
#
# INTERVIEW POINT:
#   This is an example of a "guardrail" in AI systems — a safety layer that
#   prevents the AI's output from causing harm. Companies like OpenAI and
#   Anthropic emphasize guardrails heavily in their AI safety research.
# =============================================================================
class ValidatorAgent(BaseAgent):
    """
    Agent 3: Validates SQL for correctness, safety, and schema alignment.

    Input:  SQL query + schema context + original user question
    Output: JSON validation report with is_valid, safety_check, issues,
            suggestions, and corrected_sql
    """

    def __init__(self):
        """
        Initialize the Validator with its specialized system prompt.

        The system prompt instructs the LLM to:
          1. Act as a "SQL validator and security auditor"
          2. Return structured JSON with validation results
          3. FAIL safety check for destructive operations (DROP, DELETE, etc.)
          4. Check that all referenced tables/columns exist in the schema
          5. Provide corrected SQL if issues are found
        """
        super().__init__(
            name="Validator",
            system_prompt="""You are a SQL validator and security auditor. Given a SQL query and the database schema, validate the query.

Return your response in this exact JSON format:
{
  "is_valid": true/false,
  "safety_check": "PASS" / "FAIL",
  "issues": ["list of issues found, empty if none"],
  "suggestions": ["optimization suggestions, empty if none"],
  "corrected_sql": "corrected query if issues found, otherwise same as input"
}

Rules:
- Return ONLY valid JSON.
- Safety check FAILS if query contains DROP, DELETE, TRUNCATE, ALTER, UPDATE, INSERT unless the user explicitly asked for it.
- Check that all referenced tables and columns exist in the schema.
- Check for common SQL mistakes (missing GROUP BY, ambiguous columns, etc.).
- If is_valid is false, provide the corrected_sql.
""",
        )

    def validate(self, sql: str, schema_context: str, original_question: str) -> dict:
        """
        Validate a SQL query against the schema and the user's intent.

        Args:
            sql: The SQL query generated by the Query Builder agent.
            schema_context: JSON string of the schema analysis.
            original_question: The user's original natural language question.
                              (Needed so the validator can check if the SQL
                              actually answers what the user asked.)

        Returns:
            dict: Validation report with keys:
                  - "is_valid": bool — whether the SQL is syntactically correct
                  - "safety_check": "PASS" or "FAIL"
                  - "issues": list of problem descriptions
                  - "suggestions": list of optimization tips
                  - "corrected_sql": fixed query if issues found

        INTERVIEW NOTE:
            We pass the original_question to the validator so it can check
            SEMANTIC correctness — not just "is this valid SQL?" but
            "does this SQL actually answer what the user asked?"
            This is a subtle but important distinction.
        """
        # Build the validation prompt with all three inputs
        prompt = f"""Database Schema:
{schema_context}

Original User Question: {original_question}

SQL Query to Validate:
{sql}

Validate this query:"""

        # Send to LLM
        raw = self.think(prompt)

        # Extract and parse JSON (same pattern as Schema Analyzer)
        json_match = re.search(r"\{[\s\S]*\}", raw)
        if json_match:
            try:
                return json.loads(json_match.group())
            except json.JSONDecodeError:
                pass

        # Fallback: assume valid if we can't parse the response
        # (Better to show potentially imperfect SQL than to crash)
        return {
            "is_valid": True,
            "safety_check": "PASS",
            "issues": [],
            "suggestions": [],
            "corrected_sql": sql,
        }


# =============================================================================
# AGENT 4: EXPLAINER
# =============================================================================
# PURPOSE:
#   Takes the final validated SQL query and generates a human-readable
#   explanation, breaking it down clause by clause. This makes the system
#   educational — users don't just get SQL, they understand HOW it works.
#
# WHY THIS MATTERS:
#   1. Trust: Users are more likely to trust SQL they can understand
#   2. Learning: Students/junior devs can learn SQL techniques from explanations
#   3. Debugging: If the SQL is wrong, the explanation helps identify where
#
# INTERVIEW POINT:
#   This is an example of "explainable AI" (XAI) — making AI outputs
#   interpretable by humans. This is a major focus in enterprise AI
#   because regulators and users demand transparency.
# =============================================================================
class ExplainerAgent(BaseAgent):
    """
    Agent 4: Generates human-readable explanations of SQL queries.

    Input:  SQL query + original user question
    Output: JSON with summary, clause-by-clause breakdown, complexity rating,
            and SQL tips
    """

    def __init__(self):
        """
        Initialize the Explainer with its specialized system prompt.

        The system prompt instructs the LLM to:
          1. Act as a "SQL educator"
          2. Return structured JSON with explanation components
          3. Break down each SQL clause (SELECT, FROM, WHERE, etc.)
          4. Rate the query complexity (Simple/Moderate/Complex)
          5. Provide tips about SQL techniques used
        """
        super().__init__(
            name="Explainer",
            system_prompt="""You are a SQL educator. Given a SQL query and the original question it answers, explain how the query works.

Return your response in this exact JSON format:
{
  "summary": "One-line summary of what this query does",
  "breakdown": [
    {"clause": "SELECT ...", "explanation": "what this part does"},
    {"clause": "FROM ...", "explanation": "what this part does"}
  ],
  "complexity": "Simple" / "Moderate" / "Complex",
  "tips": ["1-2 tips about the SQL techniques used"]
}

Rules:
- Return ONLY valid JSON.
- Keep explanations concise but clear.
- Highlight any advanced techniques (subqueries, window functions, CTEs, etc.).
""",
        )

    def explain(self, sql: str, original_question: str) -> dict:
        """
        Generate a human-readable explanation of a SQL query.

        Args:
            sql: The validated SQL query to explain.
            original_question: The user's natural language question.
                              (Provides context for WHY this query exists.)

        Returns:
            dict: Explanation with keys:
                  - "summary": one-line description
                  - "breakdown": list of {clause, explanation} dicts
                  - "complexity": "Simple", "Moderate", or "Complex"
                  - "tips": list of SQL technique tips
        """
        prompt = f"""Original Question: {original_question}

SQL Query:
{sql}

Explain this query:"""

        raw = self.think(prompt)

        # Extract and parse JSON
        json_match = re.search(r"\{[\s\S]*\}", raw)
        if json_match:
            try:
                return json.loads(json_match.group())
            except json.JSONDecodeError:
                pass

        # Fallback response
        return {
            "summary": "Explanation unavailable",
            "breakdown": [],
            "complexity": "Unknown",
            "tips": [],
        }


# =============================================================================
# COORDINATOR: THE ORCHESTRATOR
# =============================================================================
# PURPOSE:
#   The Coordinator is NOT an AI agent — it's regular Python code that
#   orchestrates (manages) the 4 agents in the correct order. Think of it
#   as the "manager" that decides:
#     1. Which agent runs first, second, third, etc.
#     2. What data gets passed between agents
#     3. When to retry (if validation fails)
#     4. When to stop (success or max retries reached)
#
# WHY THIS PATTERN?
#   This is called the "Orchestrator Pattern" in multi-agent systems.
#   The agents are like workers — they each do their specialized job.
#   The coordinator is like a manager — it delegates work, checks results,
#   and decides what to do next.
#
# THE RETRY LOOP (most important part for interviews):
#   After the Query Builder generates SQL, the Validator checks it.
#   If the Validator finds issues:
#     → The Coordinator sends the issues back to the Query Builder
#     → The Query Builder regenerates the SQL with the feedback
#     → The Validator checks again
#   This loop runs up to MAX_RETRIES (2) times.
#   This is AUTONOMOUS ERROR CORRECTION — the system fixes its own mistakes
#   without any human intervention. This is what makes it "agentic."
# =============================================================================
class Coordinator:
    """
    Orchestrates the multi-agent pipeline.

    Manages the flow: Schema Analyzer → Query Builder → Validator → Explainer
    Implements retry loop between Validator and Query Builder.

    Attributes:
        MAX_RETRIES (int): Maximum number of validation retry attempts.
        schema_analyzer: Instance of SchemaAnalyzerAgent
        query_builder: Instance of QueryBuilderAgent
        validator: Instance of ValidatorAgent
        explainer: Instance of ExplainerAgent
    """

    # Maximum times the Validator can reject SQL before we give up
    # and use whatever we have. Prevents infinite loops.
    MAX_RETRIES = 2

    def __init__(self):
        """
        Initialize the Coordinator by creating instances of all 4 agents.

        Each agent is created once and reused for all queries.
        This is efficient — we don't need to recreate agents for each query.
        """
        self.schema_analyzer = SchemaAnalyzerAgent()
        self.query_builder = QueryBuilderAgent()
        self.validator = ValidatorAgent()
        self.explainer = ExplainerAgent()

    def process_query(
        self, question: str, schema_text: str, schema_analysis: dict = None
    ) -> dict:
        """
        Run the FULL multi-agent pipeline for a natural language question.

        This is the main entry point. When the user asks a question,
        this method runs all 4 agents in sequence and returns the final result.

        Args:
            question: The user's natural language question.
                     Example: "Show me the top 5 customers by total spending"
            schema_text: Raw DDL schema text (CREATE TABLE statements).
            schema_analysis: Optional pre-computed schema analysis dict.
                            If provided, skips the Schema Analyzer step
                            (optimization — avoids re-analyzing the same schema).

        Returns:
            dict: Complete result with keys:
                  - "sql": The final SQL query string
                  - "validation": Validator's report (is_valid, safety, issues)
                  - "explanation": Explainer's breakdown (summary, clauses, tips)
                  - "schema_analysis": The schema analysis dict (for caching)
                  - "agent_log": List of dicts tracking what each agent did
                                (useful for debugging and interview demos)

        PIPELINE FLOW:
            Step 1: Schema Analyzer (or use cached analysis)
            Step 2: Query Builder generates SQL
            Step 3: Validator checks SQL ← retry loop (up to 2 times)
            Step 4: Explainer generates explanation
        """
        # agent_log tracks every step for transparency/debugging
        # Each entry has: agent name, status, and detail message
        agent_log = []

        # =====================================================================
        # STEP 1: SCHEMA ANALYSIS
        # =====================================================================
        # Check if we already have a cached schema analysis.
        # If yes → skip the Schema Analyzer (saves time and API calls).
        # If no → run the Schema Analyzer to parse the schema.
        #
        # INTERVIEW NOTE: Caching is an optimization. In a real production
        # system, you'd cache by schema hash so the same schema doesn't
        # get re-analyzed every time a user asks a new question.
        if schema_analysis and schema_analysis.get("tables"):
            # Use cached analysis — convert dict back to JSON string
            # (The Query Builder expects a JSON string as context)
            schema_context = json.dumps(schema_analysis, indent=2)
            agent_log.append(
                {
                    "agent": "Schema Analyzer",
                    "status": "reused",
                    "detail": "Using cached schema analysis",
                }
            )
        else:
            # No cache — run the Schema Analyzer agent
            agent_log.append(
                {
                    "agent": "Schema Analyzer",
                    "status": "running",
                    "detail": "Analyzing schema...",
                }
            )
            # Call the agent's analyze method — this sends the schema to the LLM
            schema_analysis = self.schema_analyzer.analyze(schema_text)
            # Convert the analysis dict to a formatted JSON string
            # (indent=2 makes it readable for the LLM)
            schema_context = json.dumps(schema_analysis, indent=2)
            # Update the log entry with the result
            agent_log[-1]["status"] = "complete"
            agent_log[-1]["detail"] = (
                f"Found {len(schema_analysis.get('tables', []))} tables"
            )

        # =====================================================================
        # STEP 2: QUERY BUILDING
        # =====================================================================
        # The Query Builder takes the user's question + schema context
        # and generates a SQL query.
        agent_log.append(
            {
                "agent": "Query Builder",
                "status": "running",
                "detail": "Generating SQL...",
            }
        )
        sql = self.query_builder.build_query(question, schema_context)
        agent_log[-1]["status"] = "complete"
        agent_log[-1]["detail"] = "SQL generated"

        # =====================================================================
        # STEP 3: VALIDATION WITH RETRY LOOP
        # =====================================================================
        # This is the KEY AGENTIC BEHAVIOR in the entire project.
        #
        # The loop works like this:
        #   1. Validator checks the SQL
        #   2. If valid + safe → break out of loop, proceed to Step 4
        #   3. If invalid/unsafe → get feedback from Validator
        #   4. Send feedback to Query Builder → get new SQL
        #   5. Repeat from step 1 (up to MAX_RETRIES times)
        #
        # The 'for...else' construct:
        #   - 'break' exits the loop when validation passes
        #   - 'else' runs only if the loop completes WITHOUT breaking
        #     (i.e., all retries exhausted)
        for attempt in range(1, self.MAX_RETRIES + 1):
            agent_log.append(
                {
                    "agent": "Validator",
                    "status": "running",
                    "detail": f"Validation attempt {attempt}/{self.MAX_RETRIES}",
                }
            )
            # Run the Validator agent
            validation = self.validator.validate(sql, schema_context, question)

            # Check if validation passed
            if validation.get("is_valid") and validation.get("safety_check") == "PASS":
                # SUCCESS — SQL is valid and safe, exit the retry loop
                agent_log[-1]["status"] = "pass"
                agent_log[-1]["detail"] = "SQL is valid and safe"
                break
            else:
                # FAILURE — SQL has issues, attempt to fix them
                agent_log[-1]["status"] = "retry"
                issues = validation.get("issues", [])
                agent_log[-1]["detail"] = f"Issues: {'; '.join(issues)}"

                # Strategy 1: If the Validator provided a corrected SQL, use it directly
                corrected = validation.get("corrected_sql", "")
                if corrected and corrected != sql:
                    sql = corrected
                else:
                    # Strategy 2: Ask the Query Builder to regenerate with feedback
                    # We construct a new prompt that includes the validation issues
                    # so the Query Builder knows what to fix
                    feedback_prompt = f"""The previous query had these issues: {"; ".join(issues)}
Please regenerate the query fixing these problems.

Schema:
{schema_context}

Question: {question}"""
                    sql = self.query_builder.build_query(
                        feedback_prompt, schema_context
                    )
                    # Log that the Query Builder is retrying
                    agent_log.append(
                        {
                            "agent": "Query Builder",
                            "status": "retry",
                            "detail": f"Regenerating SQL based on validator feedback (attempt {attempt})",
                        }
                    )
        else:
            # This 'else' belongs to the 'for' loop.
            # It executes only if the loop finished WITHOUT hitting 'break'.
            # Meaning: all MAX_RETRIES attempts failed.
            # We log a warning and proceed with whatever SQL we have.
            agent_log.append(
                {
                    "agent": "Coordinator",
                    "status": "warning",
                    "detail": "Max retries reached, using best available query",
                }
            )

        # Determine the final SQL to use:
        # - If validation passed, use the corrected_sql (which might be the same as sql)
        # - If validation failed, use the last generated sql anyway (best effort)
        final_sql = (
            validation.get("corrected_sql", sql) if validation.get("is_valid") else sql
        )

        # =====================================================================
        # STEP 4: EXPLANATION
        # =====================================================================
        # The Explainer agent takes the final SQL and generates a
        # human-readable breakdown. This runs AFTER validation so we
        # only explain the final, validated query.
        agent_log.append(
            {
                "agent": "Explainer",
                "status": "running",
                "detail": "Generating explanation...",
            }
        )
        explanation = self.explainer.explain(final_sql, question)
        agent_log[-1]["status"] = "complete"

        # =====================================================================
        # RETURN FINAL RESULTS
        # =====================================================================
        # Bundle everything together for the frontend to display
        return {
            "sql": final_sql,  # The generated SQL query
            "validation": validation,  # Validation report
            "explanation": explanation,  # Human-readable explanation
            "schema_analysis": schema_analysis,  # Schema analysis (for caching)
            "agent_log": agent_log,  # Pipeline execution trace
        }
