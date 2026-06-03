import { useEffect, useState } from "react";
import { ChatPanel } from "./components/ChatPanel";
import { AgentTrace } from "./components/AgentTrace";
import { CustomerTable } from "./components/CustomerTable";
import { MessageList } from "./components/MessageCard";
import { RecommendationList } from "./components/RecommendationCard";
import { ThemeToggle } from "./components/ThemeToggle";
import { useAgentStream } from "./hooks/useAgentStream";
import { getHealth, type Health } from "./services/api";

function Header({ health }: { health: Health | null }) {
  return (
    <header className="flex items-center justify-between border-b border-edge bg-surface/70 px-6 py-3 backdrop-blur-xl">
      <div className="flex items-center gap-3">
        <div className="grid h-10 w-10 place-items-center rounded-xl bg-accent-grad text-lg text-white shadow-glow">
          ◆
        </div>
        <div>
          <h1 className="font-serif text-xl font-semibold leading-tight text-ink">RM Copilot</h1>
          <p className="text-[11px] tracking-wide text-muted">Agentic AI for Banking CRM</p>
        </div>
      </div>
      <div className="flex items-center gap-2 text-[11px]">
        {health && (
          <>
            <span className="chip">
              Engine
              <span className="ml-1 font-semibold text-ink">{health.scorer}</span>
            </span>
            <span className="chip">
              AI
              <span
                className={
                  "ml-1 font-semibold " +
                  (health.llm_configured ? "text-emerald-600" : "text-amber-600")
                }
              >
                {health.llm_configured ? health.llm_provider : "offline mode"}
              </span>
            </span>
          </>
        )}
        <ThemeToggle />
      </div>
    </header>
  );
}

function EmptyResults() {
  return (
    <div className="glass grid h-full place-items-center p-6 text-center text-sm text-muted">
      <div>
        <div className="mb-3 text-3xl opacity-70">✦</div>
        Ranked customers, propensity scores, next-best-offers, and
        <br />
        compliance-checked WhatsApp drafts will appear here.
      </div>
    </div>
  );
}

export default function App() {
  const { trace, result, running, answer, send } = useAgentStream();
  const [health, setHealth] = useState<Health | null>(null);

  useEffect(() => {
    getHealth().then(setHealth).catch(() => setHealth(null));
  }, []);

  const hasResults =
    !!result &&
    !!(
      result.customers?.length ||
      result.messages?.length ||
      result.recommendations?.length
    );

  return (
    <div className="flex h-screen flex-col">
      <Header health={health} />

      <main className="grid flex-1 grid-cols-12 gap-4 overflow-hidden p-4">
        {/* Left — Chat */}
        <section className="col-span-3 overflow-y-auto">
          <ChatPanel onSend={send} running={running} answer={answer} />
        </section>

        {/* Center — Agent trace (hero) */}
        <section className="glass col-span-5 overflow-hidden p-5">
          <AgentTrace trace={trace} running={running} />
        </section>

        {/* Right — Results */}
        <section className="col-span-4 space-y-5 overflow-y-auto pr-1">
          {!hasResults && !running && <EmptyResults />}
          {result && <CustomerTable customers={result.customers || []} />}
          {result && <RecommendationList recommendations={result.recommendations || []} />}
          {result && <MessageList messages={result.messages || []} />}
        </section>
      </main>
    </div>
  );
}
