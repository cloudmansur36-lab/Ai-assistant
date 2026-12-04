import { useCallback, useEffect, useState } from "react";
import {
  api,
  ApiError,
  getToken,
  setToken,
  type AbuseReport,
  type AdminCall,
  type AdminUser,
  type AuditEntry,
  type KindUsage,
  type Overview,
  type TranscriptSegment,
} from "./api";

type Tab = "overview" | "calls" | "users" | "usage" | "abuse" | "audit";

const TABS: { id: Tab; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "calls", label: "Call sessions" },
  { id: "users", label: "Users & devices" },
  { id: "usage", label: "Usage & cost" },
  { id: "abuse", label: "Abuse" },
  { id: "audit", label: "Audit log" },
];

function formatPaise(paise: number): string {
  return `₹${(paise / 100).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
}

function Login({ onDone }: { onDone: () => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const tokens = await api.login(email, password);
      setToken(tokens.access_token);
      onDone();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Sign-in failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login-shell">
      <form className="card login-card" onSubmit={submit}>
        <div className="brand">
          <span className="brand-mark">RX</span>
          <div>
            <h1>RobinX AI</h1>
            <p className="muted">Operations console</p>
          </div>
        </div>
        <label>
          Email
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="username"
            required
          />
        </label>
        <label>
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            required
          />
        </label>
        {error && <p className="error">{error}</p>}
        <button type="submit" disabled={busy}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
        <p className="muted small">
          Only owner/admin accounts can open this console. Transcript access requires a
          support purpose and is audit-logged.
        </p>
      </form>
    </div>
  );
}

function Stat({ label, value, hint }: { label: string; value: string | number; hint?: string }) {
  return (
    <div className="card stat">
      <p className="stat-label">{label}</p>
      <p className="stat-value">{value}</p>
      {hint && <p className="muted small">{hint}</p>}
    </div>
  );
}

function OverviewTab({ data }: { data: Overview }) {
  const caps = data.telephony.capabilities as Record<string, unknown>;
  return (
    <div className="stack">
      <div className="grid">
        <Stat label="Users" value={data.users} />
        <Stat label="Calls (24h)" value={data.calls_24h} />
        <Stat label="Active sessions" value={data.active_sessions} />
        <Stat label="Failed (24h)" value={data.failed_calls_24h} />
      </div>

      <div className="grid two">
        <div className="card">
          <h2>AI voice engine</h2>
          <dl className="kv">
            <dt>Status</dt>
            <dd className={data.ai.enabled ? "ok" : "warn"}>
              {data.ai.enabled ? "configured" : "GEMINI_API_KEY not set"}
            </dd>
            <dt>Live model</dt>
            <dd>{data.ai.live_model}</dd>
            <dt>Reasoning model</dt>
            <dd>{data.ai.reasoning_model}</dd>
            <dt>Environment</dt>
            <dd>{data.env}</dd>
          </dl>
        </div>

        <div className="card">
          <h2>Telephony provider — {data.telephony.active}</h2>
          <dl className="kv">
            {Object.entries(caps).map(([key, value]) => (
              <div key={key} className="kv-row">
                <dt>{key.replaceAll("_", " ")}</dt>
                <dd>{String(value)}</dd>
              </div>
            ))}
          </dl>
          <p className="muted small">
            Capabilities come from the live adapter. Anything false or “unconfigured” is not
            operational, and the app must not display it as such.
          </p>
        </div>
      </div>

      <div className="card">
        <h2>Provider capability matrix</h2>
        <table>
          <thead>
            <tr>
              <th>Provider</th>
              <th>PSTN</th>
              <th>Media stream</th>
              <th>Transfer</th>
              <th>Conditional forwarding</th>
              <th>India</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(data.telephony.matrix).map(([name, row]) => (
              <tr key={name} className={name === data.telephony.active ? "active-row" : ""}>
                <td>{name}</td>
                <td>{String(row.pstn)}</td>
                <td>{String(row.media_stream)}</td>
                <td>{String(row.transfer)}</td>
                <td>{String(row.conditional_forwarding)}</td>
                <td>{String(row.india)}</td>
                <td className="muted">{String(row.status)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function CallsTab() {
  const [calls, setCalls] = useState<AdminCall[]>([]);
  const [status, setStatus] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [transcript, setTranscript] = useState<{
    callId: string;
    purpose: string;
    segments: TranscriptSegment[];
  } | null>(null);

  const load = useCallback(async (value: string) => {
    try {
      setCalls(await api.calls(value || undefined));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load calls");
    }
  }, []);

  useEffect(() => {
    void load(status);
  }, [load, status]);

  async function inspect(callId: string) {
    const purpose = window.prompt(
      "Support purpose (min 10 characters, e.g. ticket reference + reason):"
    );
    if (!purpose || purpose.trim().length < 10) return;
    try {
      const result = await api.transcript(callId, purpose.trim());
      setTranscript({ callId, purpose: result.purpose, segments: result.segments });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Transcript access denied");
    }
  }

  return (
    <div className="stack">
      <div className="card">
        <div className="row between">
          <h2>Call sessions</h2>
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All statuses</option>
            {["ai_active", "bridged", "completed", "failed", "blocked", "missed"].map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </div>
        <p className="muted small">
          Caller numbers are masked. Transcripts and recordings are never included in list
          responses.
        </p>
        {error && <p className="error">{error}</p>}
        <table>
          <thead>
            <tr>
              <th>Caller</th>
              <th>Status</th>
              <th>Provider</th>
              <th>Language</th>
              <th>Intent</th>
              <th>Urgency</th>
              <th>Duration</th>
              <th>Take-over</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {calls.map((call) => (
              <tr key={call.id}>
                <td>{call.from_masked}</td>
                <td>
                  <span className={`pill ${call.status}`}>{call.status}</span>
                </td>
                <td>{call.provider}</td>
                <td>{call.language ?? "—"}</td>
                <td>{call.intent ?? "—"}</td>
                <td>{call.urgency ?? "—"}</td>
                <td>{call.duration_seconds}s</td>
                <td>{call.takeover_state}</td>
                <td>
                  <button className="link" onClick={() => void inspect(call.id)}>
                    Inspect
                  </button>
                </td>
              </tr>
            ))}
            {calls.length === 0 && (
              <tr>
                <td colSpan={9} className="muted">
                  No calls recorded yet.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {transcript && (
        <div className="card">
          <div className="row between">
            <h2>Transcript</h2>
            <button className="link" onClick={() => setTranscript(null)}>
              Close
            </button>
          </div>
          <p className="muted small">Access purpose: {transcript.purpose}</p>
          <div className="transcript">
            {transcript.segments.map((segment) => (
              <p key={segment.seq}>
                <strong>{segment.speaker}</strong>
                <span className="muted small"> {segment.language ?? ""} </span>
                {segment.text}
              </p>
            ))}
            {transcript.segments.length === 0 && <p className="muted">No segments.</p>}
          </div>
        </div>
      )}
    </div>
  );
}

function UsersTab() {
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setUsers(await api.users());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load users");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function toggle(user: AdminUser) {
    try {
      const result = await api.suspend(user.id, user.is_active);
      setNotice(result.message);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Action failed");
    }
  }

  return (
    <div className="stack">
      <div className="card">
        <h2>Users</h2>
        {(notice || error) && <p className={error ? "error" : "ok"}>{error ?? notice}</p>}
        <table>
          <thead>
            <tr>
              <th>Email</th>
              <th>Name</th>
              <th>Plan</th>
              <th>Role</th>
              <th>Active</th>
              <th>Last login</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {users.map((user) => (
              <tr key={user.id}>
                <td>{user.email}</td>
                <td>{user.display_name}</td>
                <td>{user.plan}</td>
                <td>{user.role}</td>
                <td>{user.is_active ? "yes" : "suspended"}</td>
                <td className="muted">
                  {user.last_login_at ? new Date(user.last_login_at).toLocaleString() : "—"}
                </td>
                <td>
                  <button className="link" onClick={() => void toggle(user)}>
                    {user.is_active ? "Suspend" : "Reactivate"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="card">
        <h2>Data retention</h2>
        <p className="muted small">
          Deletes calls older than each owner's retention window. Irreversible.
        </p>
        <button
          onClick={async () => {
            try {
              const result = await api.retention();
              setNotice(result.message);
            } catch (err) {
              setError(err instanceof ApiError ? err.message : "Retention run failed");
            }
          }}
        >
          Run retention pass
        </button>
      </div>
    </div>
  );
}

function UsageTab() {
  const [rows, setRows] = useState<KindUsage[]>([]);
  useEffect(() => {
    void api.usage().then((data) => setRows(data.by_kind));
  }, []);
  const total = rows.reduce((sum, row) => sum + row.cost_paise, 0);
  return (
    <div className="stack">
      <div className="grid">
        <Stat label="Metered cost" value={formatPaise(total)} hint="AI + telecom only" />
        <Stat
          label="AI minutes"
          value={rows.find((r) => r.kind === "ai_minute")?.minutes ?? 0}
          hint="Gemini Live audio"
        />
        <Stat
          label="Telecom minutes"
          value={rows.find((r) => r.kind === "telecom_minute")?.minutes ?? 0}
          hint="Provider PSTN"
        />
      </div>
      <div className="card">
        <h2>Usage by kind</h2>
        <table>
          <thead>
            <tr>
              <th>Kind</th>
              <th>Minutes</th>
              <th>Cost</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.kind}>
                <td>{row.kind}</td>
                <td>{row.minutes}</td>
                <td>{formatPaise(row.cost_paise)}</td>
              </tr>
            ))}
            {rows.length === 0 && (
              <tr>
                <td colSpan={3} className="muted">
                  No metered usage yet.
                </td>
              </tr>
            )}
          </tbody>
        </table>
        <p className="muted small">
          Infrastructure (Cloud Run, Cloud SQL, Redis, storage) is a separate fixed monthly
          cost; margin must be computed from all three buckets.
        </p>
      </div>
    </div>
  );
}

function AbuseTab() {
  const [data, setData] = useState<AbuseReport | null>(null);
  useEffect(() => {
    void api.abuse().then(setData);
  }, []);
  if (!data) return <p className="muted">Loading…</p>;
  return (
    <div className="stack">
      <div className="grid">
        <Stat label="Flagged calls" value={data.flagged_calls.length} />
        <Stat label="AI minutes (24h)" value={data.ai_minutes_24h} />
      </div>
      <div className="card">
        <h2>Spam-scored calls</h2>
        <table>
          <thead>
            <tr>
              <th>Caller (masked)</th>
              <th>Spam score</th>
            </tr>
          </thead>
          <tbody>
            {data.flagged_calls.map((call) => (
              <tr key={call.id}>
                <td>{call.from_masked}</td>
                <td>{call.score.toFixed(2)}</td>
              </tr>
            ))}
            {data.flagged_calls.length === 0 && (
              <tr>
                <td colSpan={2} className="muted">
                  Nothing flagged.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function AuditTab() {
  const [entries, setEntries] = useState<AuditEntry[]>([]);
  useEffect(() => {
    void api.audit().then(setEntries);
  }, []);
  return (
    <div className="card">
      <h2>Audit log</h2>
      <table>
        <thead>
          <tr>
            <th>When</th>
            <th>Action</th>
            <th>Actor</th>
            <th>Target</th>
            <th>IP</th>
          </tr>
        </thead>
        <tbody>
          {entries.map((entry) => (
            <tr key={entry.id}>
              <td className="muted">{new Date(entry.created_at).toLocaleString()}</td>
              <td>{entry.action}</td>
              <td>{entry.actor}</td>
              <td className="muted">{entry.target ?? "—"}</td>
              <td className="muted">{entry.ip ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function App() {
  const [authed, setAuthed] = useState(Boolean(getToken()));
  const [tab, setTab] = useState<Tab>("overview");
  const [overview, setOverview] = useState<Overview | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!authed) return;
    api
      .overview()
      .then((data) => {
        setOverview(data);
        setError(null);
      })
      .catch((err) => {
        if (err instanceof ApiError && err.status === 401) {
          setToken(null);
          setAuthed(false);
        } else {
          setError(err instanceof ApiError ? err.message : "Failed to load overview");
        }
      });
  }, [authed, tab]);

  if (!authed) return <Login onDone={() => setAuthed(true)} />;

  return (
    <div className="shell">
      <aside>
        <div className="brand">
          <span className="brand-mark">RX</span>
          <div>
            <h1>RobinX AI</h1>
            <p className="muted small">Operations</p>
          </div>
        </div>
        <nav>
          {TABS.map((item) => (
            <button
              key={item.id}
              className={tab === item.id ? "nav active" : "nav"}
              onClick={() => setTab(item.id)}
            >
              {item.label}
            </button>
          ))}
        </nav>
        <button
          className="logout"
          onClick={() => {
            setToken(null);
            setAuthed(false);
          }}
        >
          Sign out
        </button>
      </aside>
      <main>
        <header>
          <h2>{TABS.find((t) => t.id === tab)?.label}</h2>
          {overview && <span className="muted small">env: {overview.env}</span>}
        </header>
        {error && <p className="error">{error}</p>}
        {tab === "overview" && overview && <OverviewTab data={overview} />}
        {tab === "calls" && <CallsTab />}
        {tab === "users" && <UsersTab />}
        {tab === "usage" && <UsageTab />}
        {tab === "abuse" && <AbuseTab />}
        {tab === "audit" && <AuditTab />}
        {tab === "overview" && !overview && <p className="muted">Loading…</p>}
      </main>
    </div>
  );
}
