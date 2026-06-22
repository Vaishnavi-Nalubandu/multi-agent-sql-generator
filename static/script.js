/*
=============================================================================
Multi-Agent SQL Query Generator — script.js (FRONTEND LOGIC)
=============================================================================

WHAT THIS FILE DOES:
    This JavaScript file handles ALL interactive behavior on the web page:
      1. Loading sample schemas when user clicks "Load Sample"
      2. Sending schema to the backend for analysis (API call)
      3. Sending questions to the backend for SQL generation (API call)
      4. Rendering the results (agent log, SQL, validation, explanation)
      5. Copy-to-clipboard functionality

HOW IT COMMUNICATES WITH THE BACKEND:
    Uses the Fetch API (modern replacement for XMLHttpRequest) to send
    HTTP POST requests to the Flask server. The server processes the request
    using the agent pipeline and returns JSON responses.

    Flow:
      User Action → JS Function → fetch() → Flask API → Agent Pipeline → JSON → JS → DOM Update

KEY CONCEPTS:
    - Async/Await: Modern way to handle asynchronous operations (API calls)
    - Fetch API: Built-in browser API for making HTTP requests
    - DOM Manipulation: Updating the page content dynamically (no page reload)
    - Event Handlers: Functions triggered by user actions (clicks, keypresses)
    - Template Literals: ES6 feature for building HTML strings with variables

=============================================================================
*/


/* =============================================================================
   GLOBAL STATE
   =============================================================================
   Variables that persist across function calls.
   
   cacheKey: Stores the schema analysis cache key returned by the server.
             When the user analyzes a schema, the server returns a cache_key.
             This key is sent with subsequent generate-query requests so the
             server can reuse the schema analysis instead of re-running it.
   ============================================================================= */
let cacheKey = "";


/* =============================================================================
   SAMPLE SCHEMAS
   =============================================================================
   Pre-written DDL schemas for demo purposes.
   
   When the user clicks "Load Sample" → "E-Commerce", the ecommerce schema
   is loaded into the textarea and automatically analyzed.
   
   These schemas are designed to showcase different SQL features:
     - E-Commerce: JOINs, aggregates (COUNT, SUM), GROUP BY
     - Hospital: Date filtering, multiple JOINs
     - University: Subqueries, ranking (ORDER BY + LIMIT)
   ============================================================================= */
const SAMPLES = {
    // E-COMMERCE SCHEMA
    // Tables: customers, products, orders, order_items
    // Relationships: customers → orders → order_items ← products
    // Good for demonstrating: JOINs, aggregates, GROUP BY, ORDER BY
    ecommerce: `CREATE TABLE customers (
    customer_id INTEGER PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    email VARCHAR(150) UNIQUE NOT NULL,
    city VARCHAR(50),
    joined_date DATE NOT NULL
);

CREATE TABLE products (
    product_id INTEGER PRIMARY KEY,
    name VARCHAR(200) NOT NULL,
    category VARCHAR(50) NOT NULL,
    price DECIMAL(10,2) NOT NULL,
    stock_quantity INTEGER DEFAULT 0
);

CREATE TABLE orders (
    order_id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL,
    order_date DATE NOT NULL,
    total_amount DECIMAL(10,2),
    status VARCHAR(20) DEFAULT 'pending',
    FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
);

CREATE TABLE order_items (
    item_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price DECIMAL(10,2) NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders(order_id),
    FOREIGN KEY (product_id) REFERENCES products(product_id)
);`,

    // HOSPITAL SCHEMA
    // Tables: doctors, patients, appointments, prescriptions
    // Relationships: doctors → appointments ← patients, appointments → prescriptions
    // Good for demonstrating: Date filtering, multiple JOINs, COUNT
    hospital: `CREATE TABLE doctors (
    doctor_id INTEGER PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    specialization VARCHAR(50) NOT NULL,
    phone VARCHAR(15),
    hire_date DATE NOT NULL
);

CREATE TABLE patients (
    patient_id INTEGER PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    date_of_birth DATE NOT NULL,
    gender CHAR(1),
    phone VARCHAR(15),
    address TEXT
);

CREATE TABLE appointments (
    appointment_id INTEGER PRIMARY KEY,
    patient_id INTEGER NOT NULL,
    doctor_id INTEGER NOT NULL,
    appointment_date DATETIME NOT NULL,
    status VARCHAR(20) DEFAULT 'scheduled',
    diagnosis TEXT,
    FOREIGN KEY (patient_id) REFERENCES patients(patient_id),
    FOREIGN KEY (doctor_id) REFERENCES doctors(doctor_id)
);

CREATE TABLE prescriptions (
    prescription_id INTEGER PRIMARY KEY,
    appointment_id INTEGER NOT NULL,
    medicine_name VARCHAR(100) NOT NULL,
    dosage VARCHAR(50) NOT NULL,
    duration_days INTEGER,
    FOREIGN KEY (appointment_id) REFERENCES appointments(appointment_id)
);`,

    // UNIVERSITY SCHEMA
    // Tables: departments, students, courses, enrollments
    // Relationships: departments → students, departments → courses, students → enrollments ← courses
    // Good for demonstrating: Subqueries, ranking, AVG, GROUP BY
    university: `CREATE TABLE departments (
    dept_id INTEGER PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    head_of_dept VARCHAR(100),
    building VARCHAR(50)
);

CREATE TABLE students (
    student_id INTEGER PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    email VARCHAR(150) UNIQUE NOT NULL,
    dept_id INTEGER NOT NULL,
    enrollment_year INTEGER NOT NULL,
    gpa DECIMAL(3,2),
    FOREIGN KEY (dept_id) REFERENCES departments(dept_id)
);

CREATE TABLE courses (
    course_id INTEGER PRIMARY KEY,
    title VARCHAR(200) NOT NULL,
    credits INTEGER NOT NULL,
    dept_id INTEGER NOT NULL,
    semester VARCHAR(20) NOT NULL,
    FOREIGN KEY (dept_id) REFERENCES departments(dept_id)
);

CREATE TABLE enrollments (
    enrollment_id INTEGER PRIMARY KEY,
    student_id INTEGER NOT NULL,
    course_id INTEGER NOT NULL,
    grade CHAR(2),
    FOREIGN KEY (student_id) REFERENCES students(student_id),
    FOREIGN KEY (course_id) REFERENCES courses(course_id)
);`
};


/* =============================================================================
   SAMPLE DROPDOWN TOGGLE
   =============================================================================
   Shows/hides the sample schema dropdown menu.
   
   The dropdown is positioned absolutely below the "Load Sample" button.
   Clicking the button toggles the .show class on the menu.
   
   We also listen for clicks outside the dropdown to close it
   (see the document.addEventListener below).
   ============================================================================= */
function toggleSamples() {
    // classList.toggle() adds the class if it's not there, removes it if it is
    document.getElementById("sampleMenu").classList.toggle("show");
}

// Close the dropdown when clicking outside of it
// e.target.closest(".sample-dropdown") checks if the click was inside the dropdown
// If NOT inside, remove the .show class to hide the menu
document.addEventListener("click", (e) => {
    if (!e.target.closest(".sample-dropdown")) {
        document.getElementById("sampleMenu").classList.remove("show");
    }
});


/* =============================================================================
   LOAD SAMPLE SCHEMA
   =============================================================================
   Called when user clicks a sample button (E-Commerce, Hospital, University).
   
   Steps:
     1. Set the textarea value to the selected sample schema
     2. Hide the dropdown menu
     3. Automatically trigger schema analysis (so the user sees results immediately)
   ============================================================================= */
function loadSample(key) {
    // Set the textarea content to the selected sample
    document.getElementById("schemaInput").value = SAMPLES[key];
    
    // Hide the dropdown menu
    document.getElementById("sampleMenu").classList.remove("show");
    
    // Auto-analyze the schema (calls the analyzeSchema function below)
    analyzeSchema();
}


/* =============================================================================
   API CALL: ANALYZE SCHEMA
   =============================================================================
   Sends the schema text to the backend for analysis.
   
   Flow:
     1. Get schema text from textarea
     2. Show loading state on button (disable + change text)
     3. Send POST request to /api/analyze-schema with schema text
     4. Receive JSON response with cache_key and analysis
     5. Store cache_key for later use
     6. Render the analysis results in the UI
   
   ERROR HANDLING:
     - If the server returns an error, show an alert
     - If the network request fails, catch the error and show an alert
     - Always re-enable the button in the finally block (even if errors occur)
   ============================================================================= */
async function analyzeSchema() {
    // Get the schema text from the textarea
    const schema = document.getElementById("schemaInput").value.trim();
    
    // Validation: Don't send empty schemas
    if (!schema) return alert("Please enter a schema first.");

    // Show loading state on the button
    const btn = document.getElementById("analyzeBtn");
    btn.disabled = true;           // Prevent double-clicks
    btn.textContent = "Analyzing...";  // Visual feedback

    try {
        // Send POST request to the backend
        // fetch() returns a Promise — we use await to wait for the response
        const res = await fetch("/api/analyze-schema", {
            method: "POST",                    // HTTP method
            headers: { "Content-Type": "application/json" },  // Tell server we're sending JSON
            body: JSON.stringify({ schema })   // Convert JS object to JSON string
        });
        
        // Parse the JSON response
        const data = await res.json();
        
        // Check if the server returned an error
        if (data.error) return alert(data.error);

        // Store the cache key for subsequent generate-query requests
        cacheKey = data.cache_key;
        
        // Render the schema analysis results in the UI
        renderSchemaAnalysis(data.analysis);
        
    } catch (err) {
        // Handle network errors, server crashes, etc.
        alert("Error analyzing schema: " + err.message);
    } finally {
        // Always re-enable the button (even if an error occurred)
        btn.disabled = false;
        btn.textContent = "Analyze Schema";
    }
}


/* =============================================================================
   API CALL: GENERATE SQL QUERY
   =============================================================================
   Sends the question + schema to the backend for SQL generation.
   This triggers the FULL multi-agent pipeline on the server.
   
   Flow:
     1. Get question from input field
     2. Get schema from textarea
     3. Show loading state (hide results, show spinner)
     4. Send POST request to /api/generate-query
     5. Receive JSON response with SQL, validation, explanation, agent_log
     6. Render all results in the UI
   
   This is the MAIN function of the application.
   ============================================================================= */
async function generateQuery() {
    // Get the question from the input field
    const question = document.getElementById("questionInput").value.trim();
    
    // Get the schema from the textarea
    const schema = document.getElementById("schemaInput").value.trim();
    
    // Validation
    if (!question) return alert("Please enter a question.");
    if (!schema) return alert("Please provide a schema first.");

    // Show loading state
    // Hide the results section and show the loading spinner
    document.getElementById("resultsSection").classList.add("hidden");
    document.getElementById("loadingState").classList.remove("hidden");
    document.getElementById("generateBtn").disabled = true;

    try {
        // Send POST request to the backend
        const res = await fetch("/api/generate-query", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                question,           // User's natural language question
                schema,             // Database schema (DDL)
                cache_key: cacheKey // Cache key from schema analysis (or empty string)
            })
        });
        
        // Parse the JSON response
        const data = await res.json();
        
        // Check for errors
        if (data.error) return alert(data.error);

        // Render all results in the UI
        renderResults(data);
        
    } catch (err) {
        alert("Error generating query: " + err.message);
    } finally {
        // Hide loading state and re-enable button
        document.getElementById("loadingState").classList.add("hidden");
        document.getElementById("generateBtn").disabled = false;
    }
}


/* =============================================================================
   RENDER: SCHEMA ANALYSIS
   =============================================================================
   Takes the schema analysis JSON from the server and renders it as HTML.
   
   The analysis contains:
     - tables: Array of table objects (name, columns, primary_key, foreign_keys)
     - relationships: Array of relationship strings
     - summary: Brief description of the database
   
   We build HTML strings using template literals and insert them into the DOM.
   ============================================================================= */
function renderSchemaAnalysis(analysis) {
    // Get the container div for schema results
    const container = document.getElementById("schemaResult");
    
    // Make it visible (remove the .hidden class)
    container.classList.remove("hidden");

    // Build HTML string
    let html = "";

    // Add the summary (if available)
    if (analysis.summary) {
        html += `<h4>${analysis.summary}</h4>`;
    }

    // Get the tables array (default to empty array if not present)
    const tables = analysis.tables || [];
    
    if (tables.length > 0) {
        // Render each table as a card
        tables.forEach((table) => {
            html += `<div class="table-card">`;
            html += `<div class="table-name">${table.name}</div>`;
            html += `<div class="col-list">`;
            
            // Render each column with color-coded constraints
            (table.columns || []).forEach((col) => {
                let cls = "";      // CSS class for color coding
                let suffix = "";   // Text to show after column type
                
                // Check if this column is a Primary Key
                if (col.constraints && col.constraints.includes("PK")) {
                    cls = "pk";        // Yellow color
                    suffix = " [PK]";
                }
                // Check if this column is a Foreign Key
                else if (col.constraints && col.constraints.includes("FK")) {
                    cls = "fk";        // Green color
                    suffix = " [FK]";
                }
                
                html += `<span class="${cls}">${col.name}: ${col.type}${suffix}</span><br>`;
            });
            
            html += `</div></div>`;
        });

        // Render relationships section (if any)
        const rels = analysis.relationships || [];
        if (rels.length > 0) {
            html += `<div class="rel-list"><strong>Relationships:</strong><br>`;
            rels.forEach((r) => { html += `${r}<br>`; });
            html += `</div>`;
        }
    } else if (analysis.raw_analysis) {
        // Fallback: If no structured tables were parsed, show raw analysis
        html += `<pre style="white-space:pre-wrap;font-size:0.8rem;color:var(--text-dim)">${analysis.raw_analysis}</pre>`;
    }

    // Insert the HTML into the container
    // innerHTML parses the string and creates DOM elements
    container.innerHTML = html;
}


/* =============================================================================
   RENDER: QUERY RESULTS
   =============================================================================
   Takes the full result JSON from the server and renders all 4 result blocks:
     1. Agent Pipeline Log
     2. Generated SQL
     3. Validation Report
     4. Query Explanation
   
   This function is called after a successful generate-query API call.
   ============================================================================= */
function renderResults(data) {
    // Make the results section visible
    document.getElementById("resultsSection").classList.remove("hidden");

    // -------------------------------------------------------------------------
    // RESULT BLOCK 1: Agent Pipeline Log
    // -------------------------------------------------------------------------
    // Shows which agents ran, their status, and detail messages.
    // Each entry gets a colored dot based on status:
    //   complete/pass → green
    //   retry → yellow
    //   warning → red
    //   running → blue (pulsing)
    const logEl = document.getElementById("agentLog");
    logEl.innerHTML = (data.agent_log || []).map((entry) => `
        <div class="log-entry">
            <div class="log-dot ${entry.status}"></div>
            <span class="log-agent">${entry.agent}</span>
            <span class="log-detail">${entry.detail}</span>
        </div>
    `).join("");
    // .map() transforms each entry into an HTML string
    // .join("") combines the array of strings into one string

    // -------------------------------------------------------------------------
    // RESULT BLOCK 2: Generated SQL
    // -------------------------------------------------------------------------
    // Display the SQL query in the code block
    document.getElementById("sqlOutput").textContent = data.sql || "No SQL generated";
    // textContent (not innerHTML) is used to prevent XSS attacks
    // If the SQL contains <script> tags, they won't be executed

    // -------------------------------------------------------------------------
    // RESULT BLOCK 3: Validation Report
    // -------------------------------------------------------------------------
    const val = data.validation || {};
    let valHtml = `
        <div class="val-row">
            <span class="val-badge ${val.is_valid ? 'pass' : 'fail'}">${val.is_valid ? 'Valid' : 'Invalid'}</span>
            <span>SQL Syntax</span>
        </div>
        <div class="val-row">
            <span class="val-badge ${val.safety_check === 'PASS' ? 'pass' : 'fail'}">${val.safety_check || 'N/A'}</span>
            <span>Safety Check</span>
        </div>
    `;
    
    // Add issues list (if any)
    if (val.issues && val.issues.length > 0) {
        valHtml += `<ul class="issues-list">${val.issues.map(i => `<li>${i}</li>`).join("")}</ul>`;
    }
    
    // Add suggestions list (if any)
    if (val.suggestions && val.suggestions.length > 0) {
        valHtml += `<strong style="font-size:0.82rem;color:var(--text-dim)">Suggestions:</strong>
                    <ul class="suggestions-list">${val.suggestions.map(s => `<li>${s}</li>`).join("")}</ul>`;
    }
    
    document.getElementById("validationReport").innerHTML = valHtml;

    // -------------------------------------------------------------------------
    // RESULT BLOCK 4: Query Explanation
    // -------------------------------------------------------------------------
    const exp = data.explanation || {};
    let expHtml = "";
    
    // Complexity badge
    if (exp.complexity) {
        expHtml += `<span class="complexity-badge">${exp.complexity}</span>`;
    }
    
    // One-line summary
    if (exp.summary) {
        expHtml += `<div class="explanation-summary">${exp.summary}</div>`;
    }
    
    // Clause-by-clause breakdown
    if (exp.breakdown && exp.breakdown.length > 0) {
        expHtml += `<div class="breakdown-list">`;
        exp.breakdown.forEach((item) => {
            expHtml += `
                <div class="breakdown-item">
                    <div class="breakdown-clause">${item.clause}</div>
                    <div class="breakdown-explanation">${item.explanation}</div>
                </div>`;
        });
        expHtml += `</div>`;
    }
    
    // Tips
    if (exp.tips && exp.tips.length > 0) {
        expHtml += `<strong style="font-size:0.82rem;color:var(--text-dim)">Tips:</strong>
                    <ul class="tips-list">${exp.tips.map(t => `<li>${t}</li>`).join("")}</ul>`;
    }
    
    document.getElementById("explanationBlock").innerHTML = expHtml;
}


/* =============================================================================
   COPY SQL TO CLIPBOARD
   =============================================================================
   Uses the modern Clipboard API to copy the generated SQL to the user's clipboard.
   Shows a "Copied!" message for 1.5 seconds as visual feedback.
   ============================================================================= */
function copySQL() {
    // Get the SQL text from the code block
    const sql = document.getElementById("sqlOutput").textContent;
    
    // Use the Clipboard API (returns a Promise)
    navigator.clipboard.writeText(sql).then(() => {
        // Success: Change button text to "Copied!"
        const btn = document.querySelector(".copy-btn");
        btn.textContent = "Copied!";
        
        // Revert back to "Copy" after 1.5 seconds
        setTimeout(() => { btn.textContent = "Copy"; }, 1500);
    });
}
