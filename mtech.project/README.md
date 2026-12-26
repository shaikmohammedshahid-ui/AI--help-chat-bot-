# AI-Powered IT Helpdesk Chatbot for Automated IT Support

## Phase 1: Architecture and environment

### Recommended stack

- **Python 3.11 or 3.12** for a stable, beginner-friendly development environment.
- **FastAPI + Uvicorn** for a small, typed REST API with interactive API documentation.
- **scikit-learn** for a transparent intent classifier using TF-IDF features and a linear classifier. It runs locally and does not require paid AI services or company data.
- **HTML, CSS, and JavaScript** for the initial browser interface. This keeps the demonstration simple to install and deploy.
- **SQLite** using Python's built-in `sqlite3` module for simulated support tickets and activity. No separate database server is required.
- **pytest** for focused automated tests.
- **Simulated ITSM adapter** for ticket creation; it can later be replaced with Jira or ServiceNow after credentials and approval are available.

The initial chatbot will return curated, intent-specific troubleshooting guidance. It will not claim to reset passwords or perform privileged IT actions. If it cannot confidently classify a request, or the user still needs help, it will offer ticket creation or human escalation.

### Architecture

```mermaid
flowchart LR
    U[User] --> UI[Browser chat UI]
    UI --> API[FastAPI chat API]
    API --> N[Text normalization]
    N --> C[scikit-learn intent classifier]
    C --> P[Response and confidence policy]
    P --> K[Curated troubleshooting knowledge]
    P --> T[Ticket service]
    T --> A[Simulated ITSM adapter]
    A --> DB[(SQLite)]
    API --> AD[Admin dashboard API]
    AD --> DB
    P --> UI
```

**Request flow:** the browser sends a message to the API; the API normalizes and classifies it; a response policy chooses troubleshooting guidance, a clarifying prompt, or escalation; unresolved issues can be saved as tickets in SQLite and receive a reference number. The admin view reads ticket and activity data from the same database.

### Planned folder structure

```text
ai-it-helpdesk-chatbot/
├── app/
│   ├── main.py                 # FastAPI application and routes
│   ├── api/                    # Chat, ticket, and admin endpoints
│   ├── chatbot/                # Preprocessing, classifier, and response logic
│   ├── services/               # Ticket creation and simulated ITSM integration
│   ├── db/                     # SQLite connection and ticket persistence
│   └── static/                 # HTML, CSS, and JavaScript frontend
├── data/
│   └── intents.json            # Sample utterances and intent labels
├── models/                     # Locally trained model artifacts
├── tests/                      # API, classifier, and ticket tests
├── docs/                       # Project report, diagrams, and presentation source
├── requirements.txt
├── .gitignore
└── README.md
```

The folders and implementation will be added incrementally in later phases rather than generating the complete application at once.

### Windows development environment

1. Install **Python 3.11 or 3.12** from [python.org](https://www.python.org/downloads/windows/). In the installer, enable **Add python.exe to PATH**.
2. Open a new PowerShell terminal in this project folder and verify:

   ```powershell
   python --version
   ```

3. Create and activate a virtual environment:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   If PowerShell blocks activation, allow it for the current terminal only:

   ```powershell
   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
   .\.venv\Scripts\Activate.ps1
   ```

4. Install the project dependencies:

   ```powershell
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```

5. Once the application is implemented, start it from the project root with:

   ```powershell
   python -m uvicorn app.main:app --reload
   ```

   The local app will be at `http://127.0.0.1:8000`; FastAPI's interactive API docs will be at `http://127.0.0.1:8000/docs`.

Do not enter real passwords, access tokens, or confidential company information into the demonstration chatbot. The initial version uses sample data and local simulated ticket storage.

## Phase 2: Sample data and intent model

The synthetic dataset in `data/intents.json` currently includes password reset, Wi-Fi connectivity, computer performance, software installation, email support, printer support, VPN support, account lockout, hardware issues, ticket creation, human escalation, and greetings. Each intent has example user messages. These examples are for development and demonstration, not a substitute for representative, permissioned service-desk data.

The training pipeline uses TF-IDF word and two-word features with logistic regression. Run these commands from the project root after completing the Windows environment setup:

```powershell
python -m app.chatbot.train_model
python -m pytest
```

Training prints a stratified holdout accuracy and per-intent report, then fits the final pipeline on all available examples and saves it to `models/intent_classifier.joblib`. The data is small and synthetic; any reported score is only a development check and must not be presented as measured real-world accuracy. The generated model is excluded from version control and can be recreated by rerunning training.

**Verification status:** The two classifier tests passed. Training was also run on the synthetic dataset; its stratified 25% holdout scored 0.417 accuracy across 24 examples (two per intent). This is a small synthetic development result, not an estimate of real-world performance. The weak score is a reason to collect and validate more representative examples before relying on the classifier.

## Phase 3: Local browser demo

The current demo serves the browser chat UI and FastAPI endpoints from one local process. It classifies chat messages with the sample intent model, returns curated category-specific troubleshooting steps, supports ticket tracking and status management, and records activity in a local SQLite file. The confidence fallback is set to 0.12 so the current short synthetic dataset can respond to the sample paraphrases; this threshold is not calibrated for production. Ticket descriptions and chat text are stored locally; do not enter confidential information.

Start the app from the project root:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000` in a browser. The selected sidebar tab is highlighted and marked for assistive technology. The chat provides suggested queries, ticket creation, and a **Clear chat** action; clearing starts a fresh conversation but does not delete saved tickets. Set the demo User ID to associate tickets with a user. Recognized issues receive category-specific numbered steps and a ticket reference. Tickets stay pending until the user confirms resolution; an initial failure triggers alternative steps, and a second failure or explicit request escalates to the assigned simulated support team. The chat offers explicit confirmation, escalation, and (after resolution) close actions. Ticket tracking queries return a table with ID, issue, priority, date, and status.

**Ticket lifecycle:** tickets store a reference, user ID, title, description, category, priority (Low, Medium, High, Critical), created/updated times, assigned team, status, resolution details, and troubleshooting event history. Supported statuses are `OPEN`, `IN_PROGRESS`, `PENDING`, `RESOLVED`, `CLOSED`, and `ESCALATED`. The application never transitions to `RESOLVED` or `CLOSED` without an explicit confirmation; only `RESOLVED` tickets can be closed. Existing SQLite records are retained and migrated additively; legacy `HD-...` references remain readable alongside new `TKT-...` references.

The API includes `POST /api/chat`, `POST /api/tickets`, `GET /api/tickets` (filters: `priority`, `status`, `user_id`), `GET /api/tickets/{reference}`, `PATCH /api/tickets/{reference}/status`, `POST /api/tickets/{reference}/notes`, and `POST /api/tickets/{reference}/close`; activity and health are available at `/api/activity` and `/api/health`. Ticket status updates enforce valid transitions; resolving and closing require `confirmed: true`. Local mode is unauthenticated; the `user_id` field is a demo ownership check, not authentication. The Render configuration switches on HTTP Basic authentication in production and fails closed if its credentials are missing.

Chat message text and ticket details are stored in the local SQLite database to support the dashboard. Password/passcode-like values and bearer tokens are redacted before persistence, but do not enter credentials or confidential information. Activity entries created before message text was added to the database cannot display their original text; the dashboard identifies these older entries. Critical ticket notifications are recorded for the configured recipient, but are not emailed until SMTP delivery is implemented and configured.

The included browser UI uses system fonts and does not require a third-party frontend service.

Critical tickets are identified by a small keyword rule covering service/production outages, suspected security incidents, and multiple users or teams affected. Their notification recipient defaults to `shaikmohammedshahid@amityonline.com`; override it before startup with `$env:HELPDESK_CRITICAL_EMAIL`. The app records a simulated notification in SQLite and labels it **not sent**. Actual email delivery is not enabled because SMTP settings have not been provided.

**Verification performed:** `pytest -q` passed all 27 tests, covering supported issue categories, ticket category/team assignment, initial and alternative troubleshooting, escalation with preserved event history, ticket tracking, ownership checks, explicit resolution and closure confirmation, legacy database migration, credential-like value redaction, production authentication, critical-priority filtering, simulated notification recording, and activity retrieval. In the running browser, a Wi-Fi ticket was created, given alternative steps after a negative response, and escalated after a second negative response. A printer ticket was created, explicitly confirmed RESOLVED, then closed; the ticket overview showed its final status. Ticket lookup by reference rendered the requested ticket table. Critical-ticket notifications remain simulated; no external email or cloud deployment has been performed.

## Render deployment (public URL with password gate)

`render.yaml` defines a single-instance Python web service, a 1 GB persistent disk mounted at `/var/data`, and a SQLite database stored on that disk. A persistent disk requires a paid Render web-service plan; the free service filesystem is ephemeral and is not suitable for keeping this app's SQLite tickets. `.python-version` selects Python 3.12.

1. Create a GitHub repository and push this project. Keep `.venv`, `.env`, `helpdesk.sqlite3`, and model artifacts out of Git; `.gitignore` already excludes these local files.
2. In the Render dashboard, create a **Blueprint** and connect the repository containing `render.yaml`.
3. When prompted, set `HELPDESK_BASIC_AUTH_USER` and `HELPDESK_BASIC_AUTH_PASSWORD` to unique credentials. Do not put these values in the repository or share them publicly.
4. Wait for the service and persistent disk to finish provisioning; Render will show the app's `onrender.com` URL. Open it and sign in with the configured shared credentials.

Production mode returns an error instead of serving the app if either credential is unset. This is a shared-password gate, not per-user authentication or authorization: every person with the shared login can access the dashboard and its tickets. Use it only for a controlled academic demo. For a real organizational deployment, add individual accounts/roles and use a managed database with backups before onboarding users. Critical-ticket email remains simulated; this deployment does not send email.
