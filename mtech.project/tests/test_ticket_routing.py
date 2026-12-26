import asyncio
import base64
import sqlite3
from types import SimpleNamespace

import pytest
from starlette.responses import Response

import app.main as helpdesk


@pytest.mark.parametrize(
    "description",
    [
        "The production system is down for everyone",
        "We suspect a data breach",
        "Multiple users cannot access the service",
    ],
)
def test_critical_incidents_are_flagged(description):
    assert helpdesk.is_critical_ticket(description)


@pytest.mark.parametrize(
    "description",
    [
        "My laptop is running slowly",
        "One user cannot sign in",
    ],
)
def test_routine_support_requests_are_not_critical(description):
    assert not helpdesk.is_critical_ticket(description)


def test_critical_ticket_records_simulated_notification(tmp_path, monkeypatch):
    monkeypatch.setattr(helpdesk, "DATABASE_PATH", tmp_path / "tickets.sqlite3")
    helpdesk.initialize_database()

    ticket = helpdesk.create_ticket("Suspected security incident: account compromised")

    assert ticket["priority"] == "Critical"
    assert ticket["notification_status"] == "simulated_not_sent"
    assert ticket["notification_recipient"] == helpdesk.CRITICAL_TICKET_EMAIL
    with sqlite3.connect(helpdesk.DATABASE_PATH) as connection:
        notification = connection.execute(
            "SELECT recipient, delivery_status FROM critical_notifications WHERE ticket_reference = ?",
            (ticket["reference"],),
        ).fetchone()
    assert notification == (helpdesk.CRITICAL_TICKET_EMAIL, "simulated_not_sent")


def test_chat_messages_are_returned_for_dashboard(tmp_path, monkeypatch):
    monkeypatch.setattr(helpdesk, "DATABASE_PATH", tmp_path / "activity.sqlite3")
    helpdesk.initialize_database()
    message = "I cannot connect to the office Wi-Fi"

    helpdesk.chat(helpdesk.ChatRequest(message=message))
    activity = helpdesk.list_activity()

    assert activity["total"] == 1
    assert activity["historical_content_unavailable"] == 0
    assert activity["activities"][0]["message"] == message


def test_ticket_list_can_filter_to_critical_priority(tmp_path, monkeypatch):
    monkeypatch.setattr(helpdesk, "DATABASE_PATH", tmp_path / "filtered-tickets.sqlite3")
    helpdesk.initialize_database()
    helpdesk.create_ticket("Routine laptop performance issue")
    critical_ticket = helpdesk.create_ticket("Production outage affecting multiple users")

    result = helpdesk.list_tickets(priority="Critical")

    assert result["total_tickets"] == 2
    assert result["critical_tickets"] == 1
    assert len(result["tickets"]) == 1
    assert result["tickets"][0]["reference"] == critical_ticket["reference"]


def use_test_database(tmp_path, monkeypatch):
    monkeypatch.setattr(helpdesk, "DATABASE_PATH", tmp_path / "workflow.sqlite3")
    helpdesk.initialize_database()


def test_issue_chat_creates_categorized_ticket_with_steps(tmp_path, monkeypatch):
    use_test_database(tmp_path, monkeypatch)

    result = helpdesk.chat(
        helpdesk.ChatRequest(message="I can't connect to the office Wi-Fi", user_id="shahid")
    )

    ticket = result["ticket"]
    assert ticket["user_id"] == "shahid"
    assert ticket["category"] == "wifi"
    assert ticket["assigned_team"] == "Network Support"
    assert ticket["status"] == "PENDING"
    assert "1." in result["reply"]
    assert "Did this resolve the issue?" in result["reply"]
    assert ticket["reference"].startswith("TKT-")


def test_ticket_workflow_alternatives_then_escalation_preserves_history(tmp_path, monkeypatch):
    use_test_database(tmp_path, monkeypatch)
    initial = helpdesk.chat(
        helpdesk.ChatRequest(message="I can't connect to the office Wi-Fi", user_id="shahid")
    )
    reference = str(initial["ticket_reference"])

    alternatives = helpdesk.chat(
        helpdesk.ChatRequest(
            message="No, it is still not resolved.",
            user_id="shahid",
            ticket_id=reference,
        )
    )
    assert alternatives["intent"] == "alternative_troubleshooting"
    assert alternatives["ticket"]["status"] == "PENDING"
    assert "alternative steps" in alternatives["reply"].lower()

    escalated = helpdesk.chat(
        helpdesk.ChatRequest(
            message="No, still broken.",
            user_id="shahid",
            ticket_id=reference,
        )
    )
    assert escalated["ticket"]["status"] == "ESCALATED"
    assert escalated["ticket"]["assigned_team"] == "Network Support"
    history_types = [event["event_type"] for event in escalated["ticket"]["history"]]
    assert "TROUBLESHOOTING" in history_types
    assert "ALTERNATIVE_TROUBLESHOOTING" in history_types


def test_ticket_resolution_and_closure_require_explicit_confirmation(tmp_path, monkeypatch):
    use_test_database(tmp_path, monkeypatch)
    result = helpdesk.chat(
        helpdesk.ChatRequest(message="My printer is offline", user_id="shahid")
    )
    reference = str(result["ticket_reference"])

    with pytest.raises(helpdesk.HTTPException) as resolve_error:
        helpdesk.update_ticket_status(reference, "RESOLVED", "shahid", "test")
    assert resolve_error.value.status_code == 409
    with pytest.raises(helpdesk.HTTPException) as close_error:
        helpdesk.close_ticket(reference, helpdesk.CloseTicketRequest(user_id="shahid", confirmed=True))
    assert close_error.value.status_code == 409

    resolved = helpdesk.chat(
        helpdesk.ChatRequest(message="Yes, the issue is resolved.", user_id="shahid", ticket_id=reference)
    )
    assert resolved["ticket"]["status"] == "RESOLVED"
    closed = helpdesk.close_ticket(
        reference,
        helpdesk.CloseTicketRequest(user_id="shahid", confirmed=True),
    )
    assert closed["status"] == "CLOSED"


def test_ticket_tracking_and_resolution_notes(tmp_path, monkeypatch):
    use_test_database(tmp_path, monkeypatch)
    ticket = helpdesk.create_ticket("shahid", "Need approved software installed", "software")

    listed = helpdesk.chat(
        helpdesk.ChatRequest(message="Show my open tickets", user_id="shahid")
    )
    assert listed["intent"] == "ticket_tracking"
    assert listed["tickets"][0]["reference"] == ticket["reference"]

    checked = helpdesk.chat(
        helpdesk.ChatRequest(message=f"Check ticket ID {ticket['reference']}", user_id="shahid")
    )
    assert checked["ticket"]["status"] == "OPEN"
    noted = helpdesk.add_ticket_note(
        str(ticket["reference"]),
        helpdesk.TicketNoteRequest(user_id="shahid", note="Approval details recorded."),
    )
    assert "Approval details recorded." in noted["resolution_details"]
    assert noted["history"][-1]["event_type"] == "RESOLUTION_NOTE"


def test_ticket_owner_is_enforced(tmp_path, monkeypatch):
    use_test_database(tmp_path, monkeypatch)
    ticket = helpdesk.create_ticket("owner", "My laptop is running slowly", "performance")

    with pytest.raises(helpdesk.HTTPException) as error:
        helpdesk.chat(
            helpdesk.ChatRequest(
                message=f"Check ticket ID {ticket['reference']}",
                user_id="another-user",
            )
        )
    assert error.value.status_code == 404


def test_credential_like_values_are_redacted_before_persistence(tmp_path, monkeypatch):
    use_test_database(tmp_path, monkeypatch)
    ticket = helpdesk.create_ticket(
        "shahid",
        "Login failed; password is Secret123 and OTP: 456789",
        "login_password",
    )

    assert "Secret123" not in ticket["description"]
    assert "456789" not in ticket["description"]
    assert "password=[REDACTED]" in ticket["description"]
    assert "OTP=[REDACTED]" in ticket["description"]

    helpdesk.record_chat_activity("password: AnotherSecret", "password_reset")
    activity = helpdesk.list_activity()
    assert "AnotherSecret" not in activity["activities"][0]["message"]


@pytest.mark.parametrize(
    ("intent", "message", "expected_category"),
    [
        ("network_connectivity", "The office internet is down", "network"),
        ("wifi_connectivity", "My wireless connection keeps dropping", "wifi"),
        ("password_reset", "I forgot my work password", "login_password"),
        ("email_support", "Outlook cannot send or receive email", "email"),
        ("software_installation", "I need approved software installed", "software"),
        ("computer_performance", "My laptop is running slowly", "performance"),
        ("printer_support", "The office printer is offline", "printer"),
        ("hardware_issue", "My keyboard is damaged", "hardware"),
    ],
)
def test_supported_issue_categories(intent, message, expected_category):
    assert helpdesk.category_for_intent(intent, message) == expected_category


def test_legacy_ticket_records_are_preserved_by_migration(tmp_path, monkeypatch):
    database = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute(
            """
            CREATE TABLE tickets (
                id INTEGER PRIMARY KEY,
                reference TEXT NOT NULL UNIQUE,
                description TEXT NOT NULL,
                status TEXT NOT NULL,
                priority TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO tickets (reference, description, status, priority, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            ("HD-20261226-ABC123", "Legacy printer issue", "Open", "Normal", "2026-12-26T10:00:00+00:00"),
        )
    monkeypatch.setattr(helpdesk, "DATABASE_PATH", database)

    helpdesk.initialize_database()
    migrated = helpdesk.read_ticket("HD-20261226-ABC123")

    assert migrated["description"] == "Legacy printer issue"
    assert migrated["title"] == "Legacy printer issue"
    assert migrated["status"] == "OPEN"
    assert migrated["priority"] == "Medium"
    assert migrated["user_id"] == "demo-user"


def test_production_basic_auth_validates_credentials():
    valid_header = "Basic " + base64.b64encode(b"demo:strong-passphrase").decode("ascii")
    wrong_header = "Basic " + base64.b64encode(b"demo:wrong-passphrase").decode("ascii")

    assert helpdesk.basic_auth_is_valid(valid_header, "demo", "strong-passphrase")
    assert not helpdesk.basic_auth_is_valid(wrong_header, "demo", "strong-passphrase")
    assert not helpdesk.basic_auth_is_valid("Bearer token", "demo", "strong-passphrase")


def test_production_middleware_requires_configured_credentials(monkeypatch):
    middleware = helpdesk.DeploymentAuthMiddleware(helpdesk.app)
    monkeypatch.setenv("HELPDESK_ENVIRONMENT", "production")
    monkeypatch.setenv("HELPDESK_BASIC_AUTH_USER", "demo")
    monkeypatch.setenv("HELPDESK_BASIC_AUTH_PASSWORD", "strong-passphrase")

    unauthorized = asyncio.run(
        middleware.dispatch(
            SimpleNamespace(headers={}),
            lambda request: asyncio.sleep(0, result=Response("ok")),
        )
    )
    assert unauthorized.status_code == 401
    assert unauthorized.headers["www-authenticate"].startswith("Basic")

    monkeypatch.delenv("HELPDESK_BASIC_AUTH_PASSWORD")
    unconfigured = asyncio.run(
        middleware.dispatch(
            SimpleNamespace(headers={}),
            lambda request: asyncio.sleep(0, result=Response("ok")),
        )
    )
    assert unconfigured.status_code == 503

    monkeypatch.setenv("HELPDESK_BASIC_AUTH_PASSWORD", "strong-passphrase")
    encoded = base64.b64encode(b"demo:strong-passphrase").decode("ascii")
    authorized = asyncio.run(
        middleware.dispatch(
            SimpleNamespace(headers={"authorization": f"Basic {encoded}"}),
            lambda request: asyncio.sleep(0, result=Response("ok")),
        )
    )
    assert authorized.status_code == 200
