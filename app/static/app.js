const messages = document.querySelector("#messages");
const input = document.querySelector("#messageInput");
const sendButton = document.querySelector("#sendButton");
const toast = document.querySelector("#toast");
const chatView = document.querySelector("#chatView");
const ticketsView = document.querySelector("#ticketsView");
const chatTab = document.querySelector("#chatTab");
const ticketsTab = document.querySelector("#ticketsTab");
const messagesCard = document.querySelector("#messagesCard");
const ticketsCard = document.querySelector("#ticketsCard");
const criticalTicketsCard = document.querySelector("#criticalTicketsCard");
const ticketList = document.querySelector("#ticketList");
const activityList = document.querySelector("#activityList");
const clearChatButton = document.querySelector("#clearChatButton");
const createTicketButton = document.querySelector("#createTicketButton");
const userIdInput = document.querySelector("#userIdInput");
const activeTicketActions = document.querySelector("#activeTicketActions");
const activeTicketLabel = document.querySelector("#activeTicketLabel");
const actionButtons = [...document.querySelectorAll(".active-ticket-buttons button")];
let toastTimer;
let requestPending = false;
let dashboardPanel = "tickets";
let activeTicketId = localStorage.getItem("helpdesk.activeTicketId") || "";
const savedUserId = localStorage.getItem("helpdesk.userId");
if (savedUserId) userIdInput.value = savedUserId;
const welcomeMessage = "Hi! I’m your IT support assistant. Tell me what’s going wrong, and I’ll suggest a few steps to try. If you still need help, I can create a ticket.";

function currentUserId() {
  return userIdInput.value.trim() || "demo-user";
}

function setActiveTicket(ticket) {
  activeTicketId = ticket && ticket.reference ? ticket.reference : "";
  if (activeTicketId) localStorage.setItem("helpdesk.activeTicketId", activeTicketId);
  else localStorage.removeItem("helpdesk.activeTicketId");
  const status = ticket ? ticket.status : "";
  activeTicketActions.classList.toggle("hidden", !ticket);
  if (!ticket) return;
  activeTicketLabel.textContent = `${ticket.reference} · ${ticket.status} · ${ticket.assigned_team || "IT Service Desk"}`;
  const canConfirm = ["OPEN", "IN_PROGRESS", "PENDING"].includes(status);
  document.querySelector("#confirmResolvedButton").classList.toggle("hidden", !canConfirm);
  document.querySelector("#stillUnresolvedButton").classList.toggle("hidden", !canConfirm);
  document.querySelector("#escalateTicketButton").classList.toggle("hidden", !canConfirm);
  document.querySelector("#closeTicketButton").classList.toggle("hidden", status !== "RESOLVED");
}

function addTicketTable(tickets) {
  if (!Array.isArray(tickets) || tickets.length === 0) return;
  const article = document.createElement("article");
  article.className = "message bot-message";
  const avatar = document.createElement("div");
  avatar.className = "message-avatar";
  avatar.textContent = "H";
  const wrap = document.createElement("div");
  wrap.className = "bubble-wrap";
  const tableWrap = document.createElement("div");
  tableWrap.className = "ticket-table-wrap";
  const table = document.createElement("table");
  table.className = "ticket-chat-table";
  const head = document.createElement("thead");
  const headingRow = document.createElement("tr");
  ["Ticket ID", "Issue", "Priority", "Created", "Status", "Action"].forEach(label => {
    const cell = document.createElement("th");
    cell.textContent = label;
    headingRow.append(cell);
  });
  head.append(headingRow);
  const body = document.createElement("tbody");
  tickets.forEach(ticket => {
    const row = document.createElement("tr");
    [
      ticket.reference,
      ticket.title || ticket.description,
      ticket.priority,
      ticket.created_at ? new Date(ticket.created_at).toLocaleDateString() : "",
      ticket.status
    ].forEach(value => {
      const cell = document.createElement("td");
      cell.textContent = value || "";
      row.append(cell);
    });
    const actionCell = document.createElement("td");
    const openButton = document.createElement("button");
    openButton.type = "button";
    openButton.textContent = "Open";
    openButton.addEventListener("click", () => {
      setActiveTicket(ticket);
      addMessage(`Ticket ${ticket.reference} is ${ticket.status}. You can continue by confirming resolution, reporting that it is unresolved, or requesting escalation.`, "bot");
    });
    actionCell.append(openButton);
    row.append(actionCell);
    body.append(row);
  });
  table.append(head, body);
  tableWrap.append(table);
  wrap.append(tableWrap);
  article.append(avatar, wrap);
  messages.append(article);
  messages.scrollTop = messages.scrollHeight;
}

function handleChatResult(result) {
  addMessage(result.reply, "bot");
  if (result.ticket) setActiveTicket(result.ticket);
  if (Array.isArray(result.tickets)) addTicketTable(result.tickets);
  if (result.ticket_reference) showToast(`Ticket ${result.ticket_reference} · ${result.ticket?.status || "updated"}`);
}

async function sendTicketAction(message) {
  if (requestPending || !activeTicketId) return;
  await sendMessage(message);
}

function showToast(message) {
  toast.textContent = message;
  toast.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("show"), 2800);
}

function addMessage(text, sender) {
  const article = document.createElement("article");
  article.className = `message ${sender === "user" ? "user-message" : "bot-message"}`;
  const avatar = document.createElement("div");
  avatar.className = "message-avatar";
  avatar.textContent = sender === "user" ? "Y" : "H";
  const wrap = document.createElement("div");
  wrap.className = "bubble-wrap";
  const speaker = document.createElement("span");
  speaker.className = "speaker";
  speaker.textContent = sender === "user" ? "YOU" : "HELPDESK AI";
  const time = document.createElement("time");
  time.textContent = new Intl.DateTimeFormat([], { hour: "2-digit", minute: "2-digit" }).format(new Date());
  speaker.append(" ", time);
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.textContent = text;
  wrap.append(speaker, bubble);
  article.append(avatar, wrap);
  messages.append(article);
  messages.scrollTop = messages.scrollHeight;
}

async function requestJson(url, options) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || "The request could not be completed.");
  }
  return data;
}

async function sendMessage(message = input.value) {
  const text = message.trim();
  if (!text || requestPending) return;
  addMessage(text, "user");
  input.value = "";
  setRequestPending(true);
  try {
    const result = await requestJson("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message: text,
        user_id: currentUserId(),
        ticket_id: activeTicketId || null
      })
    });
    handleChatResult(result);
  } catch (error) {
    addMessage(`I couldn't complete that request: ${error.message}`, "bot");
  } finally {
    setRequestPending(false);
    input.focus();
  }
}

function setRequestPending(pending) {
  requestPending = pending;
  sendButton.disabled = pending;
  clearChatButton.disabled = pending;
  createTicketButton.disabled = pending;
  actionButtons.forEach(button => { button.disabled = pending; });
}

function clearChat() {
  if (requestPending) return;
  messages.replaceChildren();
  addMessage(welcomeMessage, "bot");
  input.value = "";
  setActiveTicket(null);
  input.focus();
  showToast("Chat cleared. Support tickets remain saved.");
}

async function createTicket() {
  if (requestPending) return;
  const description = input.value.trim() || window.prompt("Briefly describe the issue (do not include passwords or codes):");
  if (!description || description.trim().length < 5) {
    if (description !== null) showToast("Please enter at least 5 characters describing the issue.");
    return;
  }
  addMessage(`Create a ticket: ${description.trim()}`, "user");
  setRequestPending(true);
  try {
    const ticket = await requestJson("/api/tickets", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ description: description.trim(), user_id: currentUserId() })
    });
    input.value = "";
    setActiveTicket(ticket);
    if (ticket.priority === "Critical") {
      addMessage(
        `Critical ticket ${ticket.reference} was created with status ${ticket.status}, assigned to ${ticket.assigned_team}. A notification was recorded for ${ticket.notification_recipient}, but no email was sent because SMTP delivery is not configured.`,
        "bot"
      );
      showToast(`Critical ticket created; email not sent.`);
    } else {
      addMessage(`Your support ticket is ${ticket.reference} (status: ${ticket.status}, priority: ${ticket.priority}, team: ${ticket.assigned_team}).`, "bot");
      showToast(`Ticket created: ${ticket.reference}`);
    }
  } catch (error) {
    addMessage(`I couldn't create the ticket: ${error.message}`, "bot");
  } finally {
    setRequestPending(false);
  }
}

function escapeHtml(text) {
  const node = document.createElement("span");
  node.textContent = text;
  return node.innerHTML;
}

async function loadTickets() {
  ticketList.innerHTML = '<div class="empty-state">Loading tickets…</div>';
  try {
    const url = dashboardPanel === "critical" ? "/api/tickets?priority=Critical" : "/api/tickets";
    const data = await requestJson(url);
    document.querySelector("#ticketCount").textContent = data.total_tickets;
    document.querySelector("#messageCount").textContent = data.chat_messages;
    document.querySelector("#criticalCount").textContent = data.critical_tickets;
    if (data.tickets.length === 0) {
      ticketList.innerHTML = dashboardPanel === "critical"
        ? '<div class="empty-state">No critical tickets have been recorded.</div>'
        : '<div class="empty-state">No tickets yet. Create one from the AI Support tab.</div>';
      return;
    }
    ticketList.innerHTML = data.tickets.map(ticket => {
      const date = new Date(ticket.created_at).toLocaleString();
      const priority = ticket.priority || "Medium";
      const priorityClass = priority.toLowerCase();
      const critical = priority === "Critical";
      const statusClass = String(ticket.status || "OPEN").toLowerCase();
      const notification = critical
        ? `<div class="notification-note">Email not sent (demo) · ${escapeHtml(ticket.notification_recipient || "")}</div>`
        : "";
      return `<div class="ticket-row">
        <div><div class="ticket-ref">${escapeHtml(ticket.reference)}</div><div class="ticket-date">${escapeHtml(date)}</div><span class="priority-badge ${escapeHtml(priorityClass)}">${escapeHtml(priority)}</span></div>
        <div><div class="ticket-description">${escapeHtml(ticket.title || ticket.description)}</div><div class="ticket-date">${escapeHtml(ticket.category || "other")}</div>${notification}</div>
        <span class="ticket-status ${escapeHtml(statusClass)}">${escapeHtml(ticket.status)}</span>
      </div>`;
    }).join("");
  } catch (error) {
    ticketList.innerHTML = `<div class="empty-state">Could not load tickets: ${escapeHtml(error.message)}</div>`;
  }
}

async function loadActivity() {
  activityList.innerHTML = '<div class="empty-state">Loading recorded messages…</div>';
  try {
    const data = await requestJson("/api/activity");
    if (data.activities.length === 0) {
      activityList.innerHTML = `<div class="activity-notice">${data.historical_content_unavailable} earlier activity records have no saved message text. New chat messages are now recorded locally.</div><div class="empty-state">No recorded message text is available yet.</div>`;
      return;
    }
    const historicalNotice = data.historical_content_unavailable
      ? `<div class="activity-notice">${data.historical_content_unavailable} earlier activity records have no saved message text. New chat messages are now recorded locally.</div>`
      : "";
    activityList.innerHTML = historicalNotice + data.activities.map(activity => {
      const date = new Date(activity.created_at).toLocaleString();
      const intent = activity.intent.replace(/_/g, " ");
      return `<article class="activity-row">
        <div class="activity-heading"><span>${escapeHtml(intent)}</span><time>${escapeHtml(date)}</time></div>
        <p>${escapeHtml(activity.message)}</p>
      </article>`;
    }).join("");
  } catch (error) {
    activityList.innerHTML = `<div class="empty-state">Could not load recorded messages: ${escapeHtml(error.message)}</div>`;
  }
}

function setDashboardPanel(panel) {
  dashboardPanel = panel;
  const showActivity = panel === "messages";
  const showCritical = panel === "critical";
  ticketList.classList.toggle("hidden", showActivity);
  activityList.classList.toggle("hidden", !showActivity);
  messagesCard.classList.toggle("selected", showActivity);
  ticketsCard.classList.toggle("selected", !showActivity && !showCritical);
  criticalTicketsCard.classList.toggle("selected", showCritical);
  messagesCard.setAttribute("aria-pressed", String(showActivity));
  ticketsCard.setAttribute("aria-pressed", String(!showActivity && !showCritical));
  criticalTicketsCard.setAttribute("aria-pressed", String(showCritical));
  document.querySelector("#dashboardPanelLabel").textContent = showActivity
    ? "CHAT ACTIVITY"
    : showCritical ? "CRITICAL INCIDENTS" : "SERVICE REQUESTS";
  document.querySelector("#dashboardListTitle").textContent = showActivity
    ? "Recent messages"
    : showCritical ? "Critical tickets" : "Recent tickets";
  if (showActivity) loadActivity();
  else loadTickets();
}

function setView(view) {
  const showTickets = view === "tickets";
  chatView.classList.toggle("hidden", showTickets);
  ticketsView.classList.toggle("hidden", !showTickets);
  chatTab.classList.toggle("active", !showTickets);
  ticketsTab.classList.toggle("active", showTickets);
  chatTab.setAttribute("aria-pressed", String(!showTickets));
  ticketsTab.setAttribute("aria-pressed", String(showTickets));
  document.querySelector("#pageTitle").textContent = showTickets ? "Ticket Overview" : "AI Support Assistant";
  if (showTickets) setDashboardPanel(dashboardPanel);
}

sendButton.addEventListener("click", () => sendMessage());
input.addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    sendMessage();
  }
});
document.querySelector("#createTicketButton").addEventListener("click", createTicket);
clearChatButton.addEventListener("click", clearChat);
document.querySelector("#confirmResolvedButton").addEventListener("click", () => sendTicketAction("Yes, the issue is resolved."));
document.querySelector("#stillUnresolvedButton").addEventListener("click", () => sendTicketAction("No, the issue is still not resolved."));
document.querySelector("#escalateTicketButton").addEventListener("click", () => sendTicketAction("Please escalate this to a human support agent."));
document.querySelector("#closeTicketButton").addEventListener("click", async () => {
  if (requestPending || !activeTicketId) return;
  setRequestPending(true);
  try {
    const ticket = await requestJson(`/api/tickets/${encodeURIComponent(activeTicketId)}/close`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user_id: currentUserId(), confirmed: true })
    });
    setActiveTicket(ticket);
    addMessage(`Ticket ${ticket.reference} is now CLOSED following your confirmation.`, "bot");
    showToast(`Ticket ${ticket.reference} closed`);
  } catch (error) {
    addMessage(`I couldn't close the ticket: ${error.message}`, "bot");
  } finally {
    setRequestPending(false);
  }
});
userIdInput.addEventListener("change", () => {
  localStorage.setItem("helpdesk.userId", currentUserId());
  setActiveTicket(null);
});
document.querySelector("#refreshTickets").addEventListener("click", () => {
  if (dashboardPanel === "messages") loadActivity();
  else loadTickets();
});
messagesCard.addEventListener("click", () => setDashboardPanel("messages"));
ticketsCard.addEventListener("click", () => setDashboardPanel("tickets"));
criticalTicketsCard.addEventListener("click", () => setDashboardPanel("critical"));
chatTab.addEventListener("click", () => setView("chat"));
ticketsTab.addEventListener("click", () => setView("tickets"));
document.querySelectorAll("[data-prompt]").forEach(button => {
  button.addEventListener("click", () => sendMessage(button.dataset.prompt));
});

if (activeTicketId) {
  requestJson(`/api/tickets/${encodeURIComponent(activeTicketId)}?user_id=${encodeURIComponent(currentUserId())}`)
    .then(setActiveTicket)
    .catch(() => setActiveTicket(null));
}
