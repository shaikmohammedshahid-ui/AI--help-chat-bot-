import base64
import binascii
import hmac
import sqlite3
from datetime import datetime, timezone
import os
from pathlib import Path
import re
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response

from app.chatbot.intent_classifier import create_classifier, load_training_data


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATASET_PATH = PROJECT_ROOT / "data" / "intents.json"
DATABASE_PATH = Path(os.getenv("HELPDESK_DATABASE_PATH", str(PROJECT_ROOT / "helpdesk.sqlite3")))
STATIC_PATH = Path(__file__).resolve().parent / "static"
CONFIDENCE_THRESHOLD = 0.12
TICKET_REFERENCE_PATTERN = re.compile(r"\b(?:TKT-\d+|HD-\d{8}-[A-F0-9]{6})\b", re.IGNORECASE)
CRITICAL_TICKET_EMAIL = os.getenv(
    "HELPDESK_CRITICAL_EMAIL",
    "shaikmohammedshahid@amityonline.com",
)
CRITICAL_KEYWORDS = (
    "system outage",
    "service outage",
    "production outage",
    "production is down",
    "system is down",
    "service is down",
    "company-wide",
    "company wide",
    "everyone is affected",
    "all users are affected",
    "multiple users",
    "multiple teams",
    "security incident",
    "suspected breach",
    "data breach",
    "ransomware",
    "malware infection",
    "account compromised",
    "unauthorized access",
    "critical issue",
    "is critical",
)

CATEGORY_GUIDANCE = {
    "network": {
        "title": "Internet and network connectivity",
        "team": "Network Support",
        "steps": [
            "Check whether other approved websites or internal services are reachable.",
            "If using Ethernet, check that the cable is firmly connected at both ends; if using Wi-Fi, confirm you are on the approved network.",
            "Disconnect and reconnect the network connection, then restart your computer.",
            "If multiple devices are affected, report a possible office network outage rather than changing router or network settings.",
        ],
        "alternatives": [
            "Check whether the issue occurs on another approved device or network connection.",
            "Record the exact error and the time it began; do not change proxy, DNS, or security settings.",
            "If the issue continues, I will send this ticket to Network Support with the troubleshooting history.",
        ],
    },
    "wifi": {
        "title": "Wi-Fi connectivity",
        "team": "Network Support",
        "steps": [
            "Make sure Wi-Fi is on and Airplane mode is off.",
            "Disconnect from the office Wi-Fi, then reconnect using the approved network.",
            "Check whether another approved device can connect to the same network.",
            "Restart your computer. If several devices cannot connect, it may be a network outage.",
        ],
        "alternatives": [
            "Forget and rejoin the approved Wi-Fi network only if your organization permits it.",
            "Move closer to an approved access point and check whether the Wi-Fi signal improves.",
            "If other devices are also affected or the problem persists, I will escalate this to Network Support.",
        ],
    },
    "login_password": {
        "title": "Login and password",
        "team": "Identity and Access Support",
        "steps": [
            "Check that your username is correct and that Caps Lock is off.",
            "Use your organization's official password-reset or account-recovery page.",
            "If the account is locked, stop retrying to avoid extending the lockout and contact IT for an unlock.",
            "Never send your password, reset link, or verification code in this chat.",
        ],
        "alternatives": [
            "Try the official self-service recovery process from a trusted device and approved network.",
            "Note the exact sign-in error and when it started; do not include your password or one-time code.",
            "If recovery fails or the account remains locked, I will escalate this to Identity and Access Support.",
        ],
    },
    "email": {
        "title": "Email access and delivery",
        "team": "Messaging Support",
        "steps": [
            "Confirm that you can reach other approved websites; email needs a working network connection.",
            "Close and reopen your approved mail application, then check its web version if available.",
            "Check whether the issue affects sending, receiving, sign-in, or one specific message.",
            "Do not share passwords or verification codes; note any exact error message.",
        ],
        "alternatives": [
            "Check the mailbox using the approved web client to determine whether the problem is device-specific.",
            "Restart the mail application and computer, then try a small test message to an approved recipient.",
            "If mail still fails, I will escalate this to Messaging Support with the observed error.",
        ],
    },
    "software": {
        "title": "Software installation request",
        "team": "Endpoint and Software Support",
        "steps": [
            "Confirm the application name and the business task it supports.",
            "Check your organization's software catalog for an approved installer and license.",
            "Do not download software from third-party sites or bypass administrator controls.",
            "If the app is not in the approved catalog, this ticket will go to Endpoint and Software Support for review.",
        ],
        "alternatives": [
            "Check whether an approved web or managed alternative is available for the same task.",
            "Add the application name, required version, business purpose, and device name to this ticket.",
            "I will escalate the installation request to Endpoint and Software Support for approval.",
        ],
    },
    "performance": {
        "title": "Slow system performance",
        "team": "Desktop Support",
        "steps": [
            "Save your work, close unused applications and browser tabs, and check whether one app is consuming resources.",
            "Restart the computer if it has been running for a long time or is waiting for updates.",
            "Check that adequate disk space remains using your organization's normal system tools.",
            "Note whether slowness happens at startup, with one application, or throughout the day.",
        ],
        "alternatives": [
            "Restart once, then test one application at a time to identify whether the slowdown is app-specific.",
            "Check for pending approved updates and available disk space; do not disable security software.",
            "If performance remains poor, I will escalate this to Desktop Support with the timing and symptoms.",
        ],
    },
    "printer": {
        "title": "Printer connectivity and printing",
        "team": "Workplace Technology Support",
        "steps": [
            "Check that the printer is powered on and has paper, toner, and no visible error.",
            "Confirm your computer is connected to the approved office network and select the correct printer.",
            "Cancel only your own stuck print job, then try printing a small test page.",
            "Record the printer name and any displayed error; do not open or repair the printer.",
        ],
        "alternatives": [
            "Check whether another approved user can print to the same printer.",
            "Remove and re-add the printer only if your organization's documented setup steps allow it.",
            "If it remains offline, I will escalate this to Workplace Technology Support.",
        ],
    },
    "hardware": {
        "title": "Hardware issue",
        "team": "Hardware Support",
        "steps": [
            "If safe, check that the device is powered and external cables are firmly connected.",
            "Restart the device once if it is responsive and doing so will not risk unsaved work.",
            "Note any lights, sounds, visible damage, or on-screen error and the device asset label.",
            "Do not open the device or attempt repairs; stop using it if there is heat, smoke, or battery swelling.",
        ],
        "alternatives": [
            "If safe, try a known-good approved cable or accessory and note whether the symptom changes.",
            "Do not continue using equipment that appears damaged or unsafe.",
            "I will escalate the issue to Hardware Support with your observations.",
        ],
    },
    "other": {
        "title": "IT support request",
        "team": "IT Service Desk",
        "steps": [],
        "alternatives": [],
    },
}

INTENT_CATEGORIES = {
    "network_connectivity": "network",
    "wifi_connectivity": "wifi",
    "password_reset": "login_password",
    "account_lockout": "login_password",
    "email_support": "email",
    "software_installation": "software",
    "computer_performance": "performance",
    "printer_support": "printer",
    "hardware_issue": "hardware",
    "vpn_support": "network",
}

STATUS_VALUES = {"OPEN", "IN_PROGRESS", "PENDING", "RESOLVED", "CLOSED", "ESCALATED"}

training_texts, training_labels = load_training_data(DATASET_PATH)
classifier = create_classifier().fit(training_texts, training_labels)

app = FastAPI(title="AI IT Helpdesk", version="0.1.0")


def basic_auth_is_valid(authorization: str, username: str, password: str) -> bool:
    scheme, separator, encoded_credentials = authorization.partition(" ")
    if scheme.lower() != "basic" or not separator:
        return False
    try:
        decoded = base64.b64decode(encoded_credentials, validate=True).decode("utf-8")
        supplied_username, supplied_password = decoded.split(":", 1)
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return False
    expected = f"{username}\0{password}"
    supplied = f"{supplied_username}\0{supplied_password}"
    return hmac.compare_digest(supplied, expected)


class DeploymentAuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        if os.getenv("HELPDESK_ENVIRONMENT", "local").lower() != "production":
            return await call_next(request)

        username = os.getenv("HELPDESK_BASIC_AUTH_USER", "")
        password = os.getenv("HELPDESK_BASIC_AUTH_PASSWORD", "")
        if not username or not password:
            return JSONResponse(
                status_code=503,
                content={"detail": "Production access credentials are not configured."},
            )
        if not basic_auth_is_valid(request.headers.get("authorization", ""), username, password):
            return Response(
                status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="Helpdesk AI"'},
            )
        return await call_next(request)


app.add_middleware(DeploymentAuthMiddleware)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    user_id: str = Field(default="demo-user", min_length=1, max_length=80)
    ticket_id: str | None = Field(default=None, max_length=40)


class TicketRequest(BaseModel):
    description: str = Field(min_length=5, max_length=2000)
    user_id: str = Field(default="demo-user", min_length=1, max_length=80)


class StatusUpdateRequest(BaseModel):
    status: str
    confirmed: bool = False
    resolution_details: str = Field(default="", max_length=2000)
    user_id: str = Field(default="demo-user", min_length=1, max_length=80)


class TicketNoteRequest(BaseModel):
    note: str = Field(min_length=1, max_length=2000)
    user_id: str = Field(default="demo-user", min_length=1, max_length=80)


class CloseTicketRequest(BaseModel):
    confirmed: bool = False
    resolution_details: str = Field(default="", max_length=2000)
    user_id: str = Field(default="demo-user", min_length=1, max_length=80)


def initialize_database() -> None:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reference TEXT NOT NULL UNIQUE,
                user_id TEXT NOT NULL DEFAULT 'demo-user',
                title TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'other',
                priority TEXT NOT NULL DEFAULT 'Medium',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT '',
                assigned_team TEXT NOT NULL DEFAULT 'IT Service Desk',
                status TEXT NOT NULL DEFAULT 'OPEN',
                resolution_details TEXT NOT NULL DEFAULT '',
                attempt_count INTEGER NOT NULL DEFAULT 0,
                notification_status TEXT NOT NULL DEFAULT 'not_required'
            )
            """
        )
        ticket_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(tickets)").fetchall()
        }
        ticket_migrations = {
            "user_id": "TEXT NOT NULL DEFAULT 'demo-user'",
            "title": "TEXT NOT NULL DEFAULT ''",
            "category": "TEXT NOT NULL DEFAULT 'other'",
            "priority": "TEXT NOT NULL DEFAULT 'Medium'",
            "updated_at": "TEXT NOT NULL DEFAULT ''",
            "assigned_team": "TEXT NOT NULL DEFAULT 'IT Service Desk'",
            "resolution_details": "TEXT NOT NULL DEFAULT ''",
            "attempt_count": "INTEGER NOT NULL DEFAULT 0",
            "notification_status": "TEXT NOT NULL DEFAULT 'not_required'",
        }
        for column, definition in ticket_migrations.items():
            if column not in ticket_columns:
                connection.execute(f"ALTER TABLE tickets ADD COLUMN {column} {definition}")
        connection.execute(
            """
            UPDATE tickets
            SET status = CASE UPPER(status)
                WHEN 'OPEN' THEN 'OPEN'
                WHEN 'IN_PROGRESS' THEN 'IN_PROGRESS'
                WHEN 'PENDING' THEN 'PENDING'
                WHEN 'RESOLVED' THEN 'RESOLVED'
                WHEN 'CLOSED' THEN 'CLOSED'
                WHEN 'ESCALATED' THEN 'ESCALATED'
                ELSE 'OPEN'
            END,
            priority = CASE UPPER(priority)
                WHEN 'CRITICAL' THEN 'Critical'
                WHEN 'HIGH' THEN 'High'
                WHEN 'LOW' THEN 'Low'
                ELSE 'Medium'
            END,
            title = CASE WHEN title = '' THEN substr(description, 1, 120) ELSE title END,
            updated_at = CASE WHEN updated_at = '' THEN created_at ELSE updated_at END
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS critical_notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_reference TEXT NOT NULL UNIQUE,
                recipient TEXT NOT NULL,
                delivery_status TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS ticket_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_reference TEXT NOT NULL,
                actor TEXT NOT NULL,
                event_type TEXT NOT NULL,
                status TEXT NOT NULL,
                details TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_activity (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                intent TEXT NOT NULL,
                message TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        activity_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(chat_activity)").fetchall()
        }
        if "message" not in activity_columns:
            connection.execute(
                "ALTER TABLE chat_activity ADD COLUMN message TEXT NOT NULL DEFAULT ''"
            )


def is_critical_ticket(description: str) -> bool:
    normalized = " ".join(description.lower().split())
    return any(keyword in normalized for keyword in CRITICAL_KEYWORDS)


def redact_sensitive_text(text: str) -> str:
    redacted = re.sub(
        r"\b(password|passwd|pwd)\s*(?:is|:|=)\s*[^\s,;]+",
        r"\1=[REDACTED]",
        text,
        flags=re.IGNORECASE,
    )
    redacted = re.sub(
        r"\b(verification code|one[- ]time code|otp|access token)\s*(?:is|:|=)\s*[^\s,;]+",
        r"\1=[REDACTED]",
        redacted,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\bBearer\s+\S+", "Bearer [REDACTED]", redacted, flags=re.IGNORECASE)


def category_for_intent(intent: str, message: str) -> str:
    normalized = message.lower()
    if re.search(r"\b(wi[\s-]?fi|wireless|hotspot)\b", normalized):
        return "wifi"
    if re.search(r"\b(internet|ethernet|wired network|network outage|lan)\b", normalized):
        return "network"
    if re.search(r"\b(email|mailbox|outlook|mail app)\b", normalized):
        return "email"
    if re.search(r"\b(printer|printing|print job)\b", normalized):
        return "printer"
    if re.search(r"\b(install|installation|software|application)\b", normalized):
        return "software"
    if re.search(r"\b(slow|sluggish|freez|lagging|performance)\b", normalized):
        return "performance"
    if re.search(r"\b(hardware|laptop|computer|monitor|keyboard|mouse|device)\b", normalized):
        if any(word in normalized for word in ("slow", "sluggish", "freez", "lagging")):
            return "performance"
        return "hardware"
    if re.search(r"\b(password|sign.?in|log.?in|locked account|account lockout)\b", normalized):
        return "login_password"
    return INTENT_CATEGORIES.get(intent, "other")


def priority_for_issue(description: str) -> str:
    if is_critical_ticket(description):
        return "Critical"
    normalized = description.lower()
    if any(word in normalized for word in ("urgent", "emergency", "business stopped", "cannot work")):
        return "High"
    if "software_installation" in normalized or "install " in normalized:
        return "Low"
    return "Medium"


def add_ticket_event(
    connection: sqlite3.Connection,
    reference: str,
    actor: str,
    event_type: str,
    status: str,
    details: str,
) -> None:
    connection.execute(
        """
        INSERT INTO ticket_events
            (ticket_reference, actor, event_type, status, details, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            reference,
            actor,
            event_type,
            status,
            details,
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
        ),
    )


def read_ticket(reference: str, include_history: bool = False) -> dict[str, object]:
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            """
            SELECT t.*, n.recipient AS notification_recipient
            FROM tickets AS t
            LEFT JOIN critical_notifications AS n ON n.ticket_reference = t.reference
            WHERE UPPER(t.reference) = UPPER(?)
            """,
            (reference,),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Ticket not found.")
        ticket = dict(row)
        if include_history:
            history = connection.execute(
                """
                SELECT actor, event_type, status, details, created_at
                FROM ticket_events
                WHERE ticket_reference = ?
                ORDER BY id
                """,
                (ticket["reference"],),
            ).fetchall()
            ticket["history"] = [dict(event) for event in history]
    return ticket


def create_ticket(
    user_id: str,
    description: str | None = None,
    category: str = "other",
    initial_status: str = "OPEN",
) -> dict[str, object]:
    if description is None:
        description = user_id
        user_id = "demo-user"
    details = redact_sensitive_text(description.strip())
    user = user_id.strip() or "demo-user"
    category_details = CATEGORY_GUIDANCE.get(category, CATEGORY_GUIDANCE["other"])
    priority = priority_for_issue(details)
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    updated_at = created_at
    notification_status = "simulated_not_sent" if priority == "Critical" else "not_required"
    with sqlite3.connect(DATABASE_PATH) as connection:
        cursor = connection.execute(
            """
            INSERT INTO tickets
                (reference, user_id, title, description, category, priority,
                 created_at, updated_at, assigned_team, status, notification_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"TKT-PENDING-{uuid4().hex}",
                user,
                details.splitlines()[0][:120],
                details,
                category,
                priority,
                created_at,
                updated_at,
                category_details["team"],
                initial_status,
                notification_status,
            ),
        )
        ticket_id = int(cursor.lastrowid)
        reference = f"TKT-{1000 + ticket_id}"
        connection.execute("UPDATE tickets SET reference = ? WHERE id = ?", (reference, ticket_id))
        add_ticket_event(connection, reference, user, "ISSUE_REPORTED", initial_status, details)
        if priority == "Critical":
            connection.execute(
                """
                INSERT INTO critical_notifications
                    (ticket_reference, recipient, delivery_status, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (reference, CRITICAL_TICKET_EMAIL, notification_status, created_at),
            )
    return read_ticket(reference, include_history=True)


STATUS_TRANSITIONS = {
    "OPEN": {"IN_PROGRESS", "PENDING", "ESCALATED"},
    "IN_PROGRESS": {"PENDING", "RESOLVED", "ESCALATED"},
    "PENDING": {"IN_PROGRESS", "RESOLVED", "ESCALATED"},
    "RESOLVED": {"IN_PROGRESS", "CLOSED"},
    "ESCALATED": {"IN_PROGRESS", "PENDING"},
    "CLOSED": set(),
}


def update_ticket_status(
    reference: str,
    status: str,
    actor: str,
    details: str,
    confirmed: bool = False,
    resolution_details: str = "",
) -> dict[str, object]:
    next_status = status.upper()
    if next_status not in STATUS_VALUES:
        raise HTTPException(status_code=422, detail="Unsupported ticket status.")
    if next_status in {"RESOLVED", "CLOSED"} and not confirmed:
        raise HTTPException(
            status_code=409,
            detail="User confirmation is required before resolving or closing a ticket.",
        )

    current = read_ticket(reference)
    current_status = str(current["status"]).upper()
    if next_status not in STATUS_TRANSITIONS[current_status]:
        raise HTTPException(
            status_code=409,
            detail=f"Ticket cannot move from {current_status} to {next_status}.",
        )
    if next_status == "CLOSED" and current_status != "RESOLVED":
        raise HTTPException(status_code=409, detail="Only a confirmed resolved ticket can be closed.")

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with sqlite3.connect(DATABASE_PATH) as connection:
        if next_status == "RESOLVED" and resolution_details.strip():
            connection.execute(
                """
                UPDATE tickets
                SET status = ?, resolution_details = ?, updated_at = ?
                WHERE reference = ?
                """,
                (next_status, resolution_details.strip(), now, current["reference"]),
            )
        else:
            connection.execute(
                "UPDATE tickets SET status = ?, updated_at = ? WHERE reference = ?",
                (next_status, now, current["reference"]),
            )
        add_ticket_event(connection, str(current["reference"]), actor, "STATUS_CHANGED", next_status, details)
    return read_ticket(str(current["reference"]), include_history=True)


def add_resolution_note(reference: str, note: str, actor: str) -> dict[str, object]:
    ticket = read_ticket(reference)
    cleaned_note = redact_sensitive_text(note.strip())
    if not cleaned_note:
        raise HTTPException(status_code=422, detail="Resolution note cannot be empty.")
    updated_resolution = "\n".join(
        value for value in (str(ticket.get("resolution_details") or "").strip(), cleaned_note) if value
    )
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.execute(
            "UPDATE tickets SET resolution_details = ?, updated_at = ? WHERE reference = ?",
            (updated_resolution, now, ticket["reference"]),
        )
        add_ticket_event(
            connection,
            str(ticket["reference"]),
            actor,
            "RESOLUTION_NOTE",
            str(ticket["status"]),
            cleaned_note,
        )
    return read_ticket(str(ticket["reference"]), include_history=True)


def record_chat_activity(message: str, intent: str) -> None:
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.execute(
            "INSERT INTO chat_activity (intent, message, created_at) VALUES (?, ?, ?)",
            (intent, redact_sensitive_text(message), datetime.now(timezone.utc).isoformat(timespec="seconds")),
        )


def record_ticket_message(ticket: dict[str, object], user_id: str, message: str) -> None:
    with sqlite3.connect(DATABASE_PATH) as connection:
        add_ticket_event(
            connection,
            str(ticket["reference"]),
            user_id,
            "USER_RESPONSE",
            str(ticket["status"]),
            redact_sensitive_text(message),
        )


def require_ticket_owner(ticket: dict[str, object], user_id: str) -> None:
    if str(ticket["user_id"]) != user_id:
        raise HTTPException(status_code=404, detail="Ticket not found for this user.")


def set_attempt_count(reference: str, count: int) -> None:
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.execute(
            "UPDATE tickets SET attempt_count = ?, updated_at = ? WHERE reference = ?",
            (count, datetime.now(timezone.utc).isoformat(timespec="seconds"), reference),
        )


def is_resolved_confirmation(message: str) -> bool:
    normalized = " ".join(message.lower().strip().split())
    exact_confirmations = {
        "yes",
        "yes, resolved",
        "resolved",
        "fixed",
        "it is fixed",
        "it's fixed",
        "it works",
        "it is working now",
        "it's working now",
        "working now",
        "problem solved",
        "issue solved",
        "that fixed it",
    }
    affirmative = bool(re.match(r"^(yes|yep|yeah)\b", normalized))
    negative_context = bool(re.search(r"\b(not|still|isn't|is not|never)\b", normalized))
    return normalized in exact_confirmations or (
        affirmative
        and not negative_context
        and bool(re.search(r"\b(fixed|resolved|working|works|solved)\b", normalized))
    )


def is_unresolved_response(message: str) -> bool:
    normalized = message.lower()
    return bool(re.match(r"^\s*(no|not yet|still)\b", normalized)) or any(
        phrase in normalized
        for phrase in (
            "not resolved",
            "not fixed",
            "still not",
            "still broken",
            "still doesn't work",
            "still does not work",
            "didn't work",
            "doesn't work",
            "does not work",
            "not working",
            "no change",
            "no,",
        )
    ) or normalized.strip() == "no"


def is_escalation_request(message: str) -> bool:
    normalized = message.lower()
    return any(word in normalized for word in ("escalate", "human agent", "technician", "support person", "talk to a person"))


def format_steps(steps: list[str]) -> str:
    return "\n".join(f"{index}. {step}" for index, step in enumerate(steps, start=1))


def ticket_tracking_request(message: str) -> tuple[str | None, str | None] | None:
    reference_match = TICKET_REFERENCE_PATTERN.search(message)
    if reference_match:
        return reference_match.group(0).upper(), None

    normalized = message.lower()
    asks_for_tickets = any(
        phrase in normalized
        for phrase in (
            "show my tickets",
            "list my tickets",
            "show all tickets",
            "show tickets",
            "list tickets",
            "my tickets",
            "ticket status",
            "status of my ticket",
            "what is my ticket",
        )
    ) or (
        "ticket" in normalized
        and any(word in normalized for word in ("show", "list", "my", "status", "open", "pending", "resolved", "closed"))
    )
    if not asks_for_tickets:
        return None

    status = next(
        (
            value
            for word, value in (
                ("in progress", "IN_PROGRESS"),
                ("open", "OPEN"),
                ("pending", "PENDING"),
                ("resolved", "RESOLVED"),
                ("closed", "CLOSED"),
                ("escalated", "ESCALATED"),
            )
            if word in normalized
        ),
        None,
    )
    return None, status


def ticket_list_for(
    user_id: str | None = None,
    status: str | None = None,
) -> list[dict[str, object]]:
    query = """
        SELECT reference, user_id, title, description, category, priority, created_at,
               assigned_team, status, resolution_details, updated_at
        FROM tickets
    """
    conditions: list[str] = []
    parameters: list[str] = []
    if user_id:
        conditions.append("user_id = ?")
        parameters.append(user_id)
    if status:
        conditions.append("status = ?")
        parameters.append(status)
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    query += " ORDER BY id DESC LIMIT 100"
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute(query, parameters).fetchall()]


def start_issue_resolution(user_id: str, message: str, category: str) -> dict[str, object]:
    guidance = CATEGORY_GUIDANCE[category]
    ticket = create_ticket(user_id, message, category)
    ticket = update_ticket_status(
        str(ticket["reference"]),
        "IN_PROGRESS",
        "chatbot",
        "Automated issue classification and troubleshooting started.",
    )

    steps = guidance["steps"]
    if not steps:
        ticket = update_ticket_status(
            str(ticket["reference"]),
            "PENDING",
            "chatbot",
            "Waiting for the user to provide more details about the IT request.",
        )
        reply = (
            f"I opened {ticket['reference']} for {guidance['title']}. "
            f"It is {ticket['status']}. Please add the application, device, and business purpose "
            "so the support team can review the request."
        )
        return {"ticket": ticket, "reply": reply}

    steps_text = format_steps(steps)
    with sqlite3.connect(DATABASE_PATH) as connection:
        add_ticket_event(
            connection,
            str(ticket["reference"]),
            "chatbot",
            "TROUBLESHOOTING",
            "IN_PROGRESS",
            steps_text,
        )
        connection.execute(
            "UPDATE tickets SET attempt_count = 1 WHERE reference = ?",
            (ticket["reference"],),
        )
    ticket = update_ticket_status(
        str(ticket["reference"]),
        "PENDING",
        "chatbot",
        "Troubleshooting steps provided; waiting for the user's confirmation.",
    )
    reply = (
        f"I categorized this as {guidance['title']} and created ticket "
        f"{ticket['reference']} (status: PENDING; team: {ticket['assigned_team']}).\n\n"
        f"Try these steps:\n{steps_text}\n\n"
        "Did this resolve the issue? Reply yes if fixed or no if it is still happening. "
        "The ticket will not be marked resolved until you confirm."
    )
    if ticket["priority"] == "Critical":
        reply += (
            f"\n\nCritical ticket notification recorded for {CRITICAL_TICKET_EMAIL}; "
            "email has not been sent because SMTP is not configured."
        )
    return {"ticket": ticket, "reply": reply}


initialize_database()


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/chat")
def chat(request: ChatRequest) -> dict[str, object]:
    message = request.message.strip()
    if not message:
        raise HTTPException(status_code=422, detail="Please enter a message.")

    probabilities = classifier.predict_proba([message])[0]
    best_index = int(probabilities.argmax())
    intent = str(classifier.classes_[best_index])
    confidence = float(probabilities[best_index])
    user_id = request.user_id.strip() or "demo-user"
    category = category_for_intent(intent, message)
    record_chat_activity(message, intent)

    tracking_request = ticket_tracking_request(message)
    if tracking_request is not None:
        reference, status = tracking_request
        if reference:
            ticket = read_ticket(reference, include_history=True)
            require_ticket_owner(ticket, user_id)
            return {
                "intent": "ticket_tracking",
                "confidence": confidence,
                "reply": (
                    f"Ticket {ticket['reference']} is {ticket['status']} "
                    f"({ticket['priority']} priority), assigned to {ticket['assigned_team']}."
                ),
                "ticket_reference": ticket["reference"],
                "ticket": ticket,
                "tickets": [ticket],
            }
        all_tickets = "all" in message.lower()
        tickets = ticket_list_for(None if all_tickets else user_id, status)
        status_label = f" with status {status}" if status else ""
        scope = "all matching tickets" if all_tickets else "your matching tickets"
        return {
            "intent": "ticket_tracking",
            "confidence": confidence,
            "reply": f"Here are {scope}{status_label}.",
            "ticket_reference": None,
            "tickets": tickets,
        }

    if confidence < CONFIDENCE_THRESHOLD and not request.ticket_id:
        return {
            "intent": "unknown",
            "confidence": confidence,
            "reply": (
                "I’m not confident I understood the issue. Please describe what is failing "
                "(for example Wi-Fi, email, login, software, printer, or hardware), or use "
                "Create ticket. Do not include passwords or verification codes."
            ),
            "ticket_reference": None,
        }

    if intent in {"greeting", "thanks"} and not request.ticket_id:
        return {
            "intent": intent,
            "confidence": confidence,
            "reply": (
                "Hello! Describe the IT issue you are experiencing and I’ll suggest "
                "specific troubleshooting steps."
                if intent == "greeting"
                else "You’re welcome. Let me know whether the suggested steps resolved the issue."
            ),
            "ticket_reference": None,
        }

    if request.ticket_id:
        ticket = read_ticket(request.ticket_id, include_history=True)
        require_ticket_owner(ticket, user_id)
        if (
            category != "other"
            and category != str(ticket["category"])
            and not is_escalation_request(message)
            and not is_resolved_confirmation(message)
            and not is_unresolved_response(message)
        ):
            result = start_issue_resolution(user_id, message, category)
            return {
                "intent": intent,
                "confidence": confidence,
                "reply": result["reply"],
                "ticket_reference": result["ticket"]["reference"],
                "ticket": result["ticket"],
            }
        record_ticket_message(ticket, user_id, message)
        current_status = str(ticket["status"])

        if is_escalation_request(message):
            if current_status == "ESCALATED":
                return {
                    "intent": "human_escalation",
                    "confidence": confidence,
                    "reply": (
                        f"Ticket {ticket['reference']} is already ESCALATED to "
                        f"{ticket['assigned_team']}. Your troubleshooting history is retained."
                    ),
                    "ticket_reference": ticket["reference"],
                    "ticket": ticket,
                }
            if current_status == "RESOLVED":
                ticket = update_ticket_status(
                    str(ticket["reference"]),
                    "IN_PROGRESS",
                    user_id,
                    "User reopened the issue and requested human assistance.",
                )
            ticket = update_ticket_status(
                str(ticket["reference"]),
                "ESCALATED",
                user_id,
                f"User requested human IT support. Previous troubleshooting retained.",
            )
            return {
                "intent": "human_escalation",
                "confidence": confidence,
                "reply": (
                    f"I’ve escalated {ticket['reference']} to {ticket['assigned_team']}. "
                    "Its status is ESCALATED, and the ticket history retains the earlier "
                    "troubleshooting details. A support agent must follow up."
                ),
                "ticket_reference": ticket["reference"],
                "ticket": ticket,
            }

        if is_resolved_confirmation(message):
            ticket = update_ticket_status(
                str(ticket["reference"]),
                "RESOLVED",
                user_id,
                "User explicitly confirmed the issue is fixed.",
                confirmed=True,
                resolution_details="User confirmed that the reported issue is resolved.",
            )
            return {
                "intent": "resolution_confirmation",
                "confidence": confidence,
                "reply": (
                    f"Thank you for confirming. Ticket {ticket['reference']} is now RESOLVED. "
                    "It has not been closed; you or IT can close it after any required follow-up."
                ),
                "ticket_reference": ticket["reference"],
                "ticket": ticket,
            }

        if is_unresolved_response(message):
            if int(ticket["attempt_count"]) >= 2:
                ticket = update_ticket_status(
                    str(ticket["reference"]),
                    "ESCALATED",
                    "chatbot",
                    "The user reports that the initial and alternative troubleshooting did not resolve the issue.",
                )
                return {
                    "intent": "human_escalation",
                    "confidence": confidence,
                    "reply": (
                        f"The initial and alternative steps did not resolve the issue, so "
                        f"{ticket['reference']} is now ESCALATED to {ticket['assigned_team']}. "
                        "Your earlier troubleshooting details remain attached."
                    ),
                    "ticket_reference": ticket["reference"],
                    "ticket": ticket,
                }

            category = str(ticket["category"])
            guidance = CATEGORY_GUIDANCE.get(category, CATEGORY_GUIDANCE["other"])
            alternatives = guidance["alternatives"]
            ticket = update_ticket_status(
                str(ticket["reference"]),
                "IN_PROGRESS",
                "chatbot",
                "User reported that the initial steps did not resolve the issue; trying alternatives.",
            )
            alternatives_text = format_steps(alternatives)
            with sqlite3.connect(DATABASE_PATH) as connection:
                add_ticket_event(
                    connection,
                    str(ticket["reference"]),
                    "chatbot",
                    "ALTERNATIVE_TROUBLESHOOTING",
                    "IN_PROGRESS",
                    alternatives_text,
                )
            set_attempt_count(str(ticket["reference"]), int(ticket["attempt_count"]) + 1)
            ticket = update_ticket_status(
                str(ticket["reference"]),
                "PENDING",
                "chatbot",
                "Alternative troubleshooting steps provided; waiting for the user's confirmation.",
            )
            return {
                "intent": "alternative_troubleshooting",
                "confidence": confidence,
                "reply": (
                    f"Thanks for letting me know. Try these alternative steps for "
                    f"{guidance['title']}:\n{alternatives_text}\n\n"
                    "Did this resolve it? Reply yes if fixed, no if it is still "
                    "happening, or ask me to escalate to a human agent."
                ),
                "ticket_reference": ticket["reference"],
                "ticket": ticket,
            }

        return {
            "intent": intent,
            "confidence": confidence,
            "reply": (
                f"I’ve added your update to {ticket['reference']}. Please reply yes if "
                "the issue is resolved, no if it is still happening, or ask for a human "
                "agent. The ticket remains "
                f"{ticket['status']} until you confirm a resolution."
            ),
            "ticket_reference": ticket["reference"],
            "ticket": ticket,
        }

    if intent == "human_escalation":
        category = category if category != "other" else "other"
        ticket = create_ticket(user_id, message, category)
        ticket = update_ticket_status(
            str(ticket["reference"]),
            "ESCALATED",
            user_id,
            "User requested human IT support.",
        )
        return {
            "intent": intent,
            "confidence": confidence,
            "reply": (
                f"I created {ticket['reference']} and escalated it to {ticket['assigned_team']}. "
                "A support agent must follow up."
            ),
            "ticket_reference": ticket["reference"],
            "ticket": ticket,
        }

    if category == "other":
        if intent == "create_ticket":
            ticket = create_ticket(user_id, message, category)
            ticket = update_ticket_status(
                str(ticket["reference"]),
                "PENDING",
                "chatbot",
                "Waiting for additional information to route the request.",
            )
            return {
                "intent": intent,
                "confidence": confidence,
                "reply": (
                    f"I created {ticket['reference']} with status PENDING. Please add the "
                    "affected application or device, what you were trying to do, and any "
                    "error shown. Do not include passwords or verification codes."
                ),
                "ticket_reference": ticket["reference"],
                "ticket": ticket,
            }
        return {
            "intent": "unknown",
            "confidence": confidence,
            "reply": (
                "Please tell me whether this is about network/Wi-Fi, login/password, email, "
                "software, performance, a printer, or hardware. I can then provide relevant "
                "steps or create a ticket."
            ),
            "ticket_reference": None,
        }

    result = start_issue_resolution(user_id, message, category)
    return {
        "intent": intent,
        "confidence": confidence,
        "reply": result["reply"],
        "ticket_reference": result["ticket"]["reference"],
        "ticket": result["ticket"],
    }


@app.post("/api/tickets")
def submit_ticket(request: TicketRequest) -> dict[str, object]:
    description = request.description.strip()
    if len(description) < 5:
        raise HTTPException(status_code=422, detail="Please describe the issue in at least 5 characters.")
    prediction = str(classifier.predict([description])[0])
    category = category_for_intent(prediction, description)
    return create_ticket(request.user_id, description, category)


@app.get("/api/tickets")
def list_tickets(
    priority: str | None = None,
    status: str | None = None,
    user_id: str | None = None,
) -> dict[str, object]:
    if priority is not None and priority not in {"Critical", "High", "Medium", "Low"}:
        raise HTTPException(status_code=422, detail="Priority must be Critical, High, Medium, or Low.")
    if status is not None:
        status = status.upper()
        if status not in STATUS_VALUES:
            raise HTTPException(status_code=422, detail="Unsupported ticket status.")

    with sqlite3.connect(DATABASE_PATH) as connection:
        activity_count = connection.execute("SELECT COUNT(*) FROM chat_activity").fetchone()[0]
        ticket_count = connection.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
        critical_count = connection.execute(
            "SELECT COUNT(*) FROM tickets WHERE priority = 'Critical'"
        ).fetchone()[0]

    tickets = ticket_list_for(user_id, status)
    if priority:
        tickets = [ticket for ticket in tickets if ticket["priority"] == priority]
    return {
        "tickets": tickets,
        "chat_messages": activity_count,
        "total_tickets": ticket_count,
        "critical_tickets": critical_count,
    }


@app.get("/api/tickets/{reference}")
def get_ticket(reference: str, user_id: str | None = None) -> dict[str, object]:
    ticket = read_ticket(reference, include_history=True)
    if user_id is not None:
        require_ticket_owner(ticket, user_id)
    return ticket


@app.patch("/api/tickets/{reference}/status")
def change_ticket_status(reference: str, request: StatusUpdateRequest) -> dict[str, object]:
    current = read_ticket(reference)
    require_ticket_owner(current, request.user_id)
    return update_ticket_status(
        reference,
        request.status,
        request.user_id,
        "Status updated through ticket management.",
        confirmed=request.confirmed,
        resolution_details=request.resolution_details,
    )


@app.post("/api/tickets/{reference}/notes")
def add_ticket_note(reference: str, request: TicketNoteRequest) -> dict[str, object]:
    current = read_ticket(reference)
    require_ticket_owner(current, request.user_id)
    return add_resolution_note(reference, request.note, request.user_id)


@app.post("/api/tickets/{reference}/close")
def close_ticket(reference: str, request: CloseTicketRequest) -> dict[str, object]:
    current = read_ticket(reference)
    require_ticket_owner(current, request.user_id)
    if not request.confirmed:
        raise HTTPException(status_code=409, detail="Explicit user confirmation is required to close a ticket.")
    if request.resolution_details.strip():
        add_resolution_note(reference, request.resolution_details, request.user_id)
    return update_ticket_status(
        reference,
        "CLOSED",
        request.user_id,
        "User explicitly confirmed ticket closure.",
        confirmed=True,
    )


@app.get("/api/activity")
def list_activity() -> dict[str, object]:
    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.row_factory = sqlite3.Row
        activities = connection.execute(
            """
            SELECT id, message, intent, created_at
            FROM chat_activity
            WHERE message <> ''
            ORDER BY id DESC
            LIMIT 100
            """
        ).fetchall()
        activity_count = connection.execute("SELECT COUNT(*) FROM chat_activity").fetchone()[0]
        recorded_count = connection.execute(
            "SELECT COUNT(*) FROM chat_activity WHERE message <> ''"
        ).fetchone()[0]

    return {
        "activities": [dict(activity) for activity in activities],
        "total": activity_count,
        "historical_content_unavailable": activity_count - recorded_count,
    }


app.mount("/", StaticFiles(directory=STATIC_PATH, html=True), name="static")
