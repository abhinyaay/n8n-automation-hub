/* Live view over the mock SaaS stack. Polls /state and re-renders. */

const $ = (id) => document.getElementById(id);
const esc = (value) =>
  String(value ?? "").replace(/[&<>"]/g, (ch) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[ch],
  );
const money = (amount, currency) =>
  `${Number(amount || 0).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })} ${String(currency || "usd").toUpperCase()}`;
const clock = (iso) => (iso ? new Date(iso).toLocaleTimeString() : "—");

const STATUS_CLASS = {
  new: "pill-new",
  invoiced: "pill-invoiced",
  refunded: "pill-refunded",
  needs_review: "pill-review",
  rejected: "pill-rejected",
  failed: "pill-failed",
};

const LEVEL_CLASS = { alert: "bad", warn: "warn", success: "good", info: "info" };

function renderStats(state) {
  const stats = state.stats || {};
  const byRoute = stats.by_route || {};
  const pending = (state.rows || []).filter((row) => row.status === "new").length;
  const failed = (stats.by_outcome || {}).failed || 0;

  const tiles = [
    { label: "records processed", value: stats.total || 0 },
    { label: "awaiting run", value: pending },
    { label: "invoiced", value: byRoute.invoice || 0 },
    { label: "refunded", value: byRoute.refund || 0 },
    { label: "sent to a human", value: byRoute.human_review || 0 },
    { label: "retries", value: stats.retries || 0 },
    { label: "failed runs", value: failed, alert: failed > 0 },
    { label: "avg run", value: `${stats.avg_duration_ms || 0}ms` },
  ];

  $("stats").innerHTML = tiles
    .map(
      (tile) =>
        `<div class="stat${tile.alert ? " alert" : ""}"><b>${esc(tile.value)}</b><span>${esc(
          tile.label,
        )}</span></div>`,
    )
    .join("");
}

function renderRows(rows) {
  if (!rows?.length) {
    $("rows").innerHTML = '<tr><td class="empty">No rows.</td></tr>';
    return;
  }
  const head = `<tr>
      <th>Row</th><th>Record</th><th>Company</th><th>Type</th>
      <th>Amount</th><th>Message</th><th>Status</th><th>Workflow note</th>
    </tr>`;
  const body = rows
    .map(
      (row) => `<tr>
        <td class="num">${esc(row.row)}</td>
        <td class="num">${esc(row.record_id)}</td>
        <td>${esc(row.company)}<br /><span class="mono" style="opacity:.6">${esc(row.email)}</span></td>
        <td>${esc(row.type)}</td>
        <td class="num">${esc(money(row.amount, row.currency))}</td>
        <td class="msg">${esc(row.message).slice(0, 150)}${row.message?.length > 150 ? "…" : ""}</td>
        <td><span class="pill ${STATUS_CLASS[row.status] || "pill-new"}">${esc(row.status)}</span></td>
        <td class="msg">${esc(row.note || "")}</td>
      </tr>`,
    )
    .join("");
  $("rows").innerHTML = head + body;
}

function feed(id, items, render) {
  const node = $(id);
  if (!items?.length) {
    node.innerHTML = '<p class="empty">Nothing yet — run the workflow.</p>';
    return;
  }
  node.innerHTML = items.map(render).join("");
}

function renderAll(state) {
  $("engine").textContent = `triage: ${state.triage_engine}`;
  $("clock").textContent = `updated ${new Date().toLocaleTimeString()}`;

  renderStats(state);
  renderRows(state.rows);

  feed("slack", state.slack, (message) => {
    const level = LEVEL_CLASS[message.level] || "info";
    return `<div class="item ${level}">
        <div class="meta"><b>#${esc(message.channel)}</b><span>${esc(clock(message.ts))}</span></div>
        <div class="body">${esc(message.text)}</div>
      </div>`;
  });

  feed("runs", state.runs, (run) => {
    const level = run.outcome === "failed" ? "bad" : run.outcome === "skipped" ? "warn" : "good";
    const retries = run.attempts > 1 ? ` · ${run.attempts} attempts` : "";
    return `<div class="item ${level}">
        <div class="meta">
          <b>${esc(run.record_id)}</b>
          <span>${esc(run.route || "—")} · ${esc(run.outcome)}${esc(retries)}</span>
          <span>${esc(run.duration_ms || 0)}ms · ${esc(clock(run.logged_at))}</span>
        </div>
        <div class="body">${esc(run.detail || "")}</div>
      </div>`;
  });

  const crm = [
    ...(state.tasks || []).map((task) => ({
      kind: "task",
      level: "warn",
      title: task.properties?.subject || "Review task",
      body: `owner: ${task.properties?.hs_task_owner || "unassigned"} · priority: ${
        task.properties?.hs_task_priority || "—"
      }\n${task.properties?.hs_task_body || ""}`,
      at: task.createdAt,
    })),
    ...(state.deals || []).map((deal) => ({
      kind: "deal",
      level: "good",
      title: deal.properties?.dealname || "Deal",
      body: `stage: ${deal.properties?.dealstage} · ${money(
        deal.properties?.amount,
        deal.properties?.currency,
      )}`,
      at: deal.createdAt,
    })),
    ...(state.contacts || []).map((contact) => ({
      kind: "contact",
      level: "info",
      title: `${contact.properties?.firstname || ""} ${contact.properties?.lastname || ""}`.trim() ||
        contact.properties?.email,
      body: `${contact.properties?.email} · ${contact.properties?.company || ""}`,
      at: contact.createdAt,
    })),
  ];
  feed("crm", crm, (entry) => `<div class="item ${entry.level}">
      <div class="meta"><b>${esc(entry.title)}</b><span>${esc(entry.kind)} · ${esc(
    clock(entry.at),
  )}</span></div>
      <div class="body">${esc(entry.body)}</div>
    </div>`);

  const payments = [
    ...(state.refunds || []).map((refund) => ({
      level: "info",
      title: `refund ${refund.id}`,
      body: `${money(refund.amount, refund.currency)} · ${refund.reason || ""}`,
      at: refund.created,
    })),
    ...(state.payment_links || []).map((link) => ({
      level: "good",
      title: `payment link ${link.id}`,
      body: `${money(link.amount, link.currency)} · ${link.customer_email}\n${link.url}`,
      at: link.created,
    })),
  ];
  feed("payments", payments, (entry) => `<div class="item ${entry.level}">
      <div class="meta"><b>${esc(entry.title)}</b><span>${esc(clock(entry.at))}</span></div>
      <div class="body">${esc(entry.body)}</div>
    </div>`);

  feed("emails", state.emails, (mail) => `<div class="item ${mail.delivered ? "good" : "bad"}">
      <div class="meta"><b>${esc(mail.subject)}</b><span>to ${esc(mail.to)} · ${esc(
    clock(mail.sent_at),
  )}</span></div>
      <div class="body">${esc(String(mail.body).slice(0, 260))}${
    String(mail.body).length > 260 ? "…" : ""
  }</div>
    </div>`);
}

async function tick() {
  try {
    const response = await fetch("/state");
    if (response.ok) renderAll(await response.json());
  } catch {
    $("clock").textContent = "mock stack unreachable";
  }
}

async function post(path, body) {
  await fetch(path, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  await tick();
}

$("fail-once").onclick = () => post("/admin/chaos", { payments_fail_next: 1 });
$("fail-three").onclick = () => post("/admin/chaos", { payments_fail_next: 3 });
$("reset").onclick = () => {
  if (confirm("Reset the sheet, CRM, payments, Slack and run log to the seed state?")) {
    void post("/admin/reset");
  }
};

void tick();
setInterval(tick, 2000);
