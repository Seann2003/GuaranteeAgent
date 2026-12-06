"use client";

import dynamic from "next/dynamic";
import { useEffect, useRef, useState } from "react";
import { AgentMetrics, Amount } from "./dashboard";
import { money, sum, type Activity, type Agent, type Edge, type Network } from "./model";

const Scene = dynamic(() => import("./scene"), { ssr: false, loading: () => <p role="status">Loading 3D scene…</p> });
const readable = (kind: string) => kind.toLowerCase().replaceAll("_", " ");

export function NetworkReplay({ network, edges, events, simulation = false }: {
  network: Network; edges: Edge[]; events: Activity[]; simulation?: boolean;
}) {
  const [view, setView] = useState<"table" | "3d">("table");
  const [reduced, setReduced] = useState(false);
  const [unsupported, setUnsupported] = useState(false);
  const [seq, setSeq] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [selected, setSelected] = useState("");
  const [edgeIndex, setEdgeIndex] = useState("");
  const log = useRef<HTMLOListElement>(null);
  useEffect(() => {
    const list = log.current;
    if (!list) return;
    if (seq === 0) {
      list.scrollTop = 0;
      return;
    }
    const row = list.querySelector('[aria-current="true"]');
    if (!row) return;
    const { top, bottom } = row.getBoundingClientRect();
    const bounds = list.getBoundingClientRect();
    if (top < bounds.top) list.scrollTop += top - bounds.top;
    else if (bottom > bounds.bottom) list.scrollTop += bottom - bounds.bottom;
  }, [seq]);
  const active = events[seq - 1];
  const seen = events.slice(0, seq);
  const defaulted = seen.filter(event => event.type === "AGENT_DEFAULTED").map(event => event.fromAgentId);
  const agents = network.agents.map(agent => {
    if (!simulation) return agent;
    const pledges = edges.filter(edge => edge.type === "guarantee" && edge.fromAgentId === agent.id &&
      seen.some(event => event.type === "LOAN_FUNDED" && event.toAgentId === edge.toAgentId));
    const debt = seen.find(event => event.type === "LOAN_FUNDED" && event.toAgentId === agent.id)?.amountBaseUnits ?? "0";
    const resolved = seen.some(event => event.type === "RECOVERY_RECORDED" && event.fromAgentId === agent.id);
    const activePledges = pledges.filter(pledge => !seen.some(event =>
      event.type === "RECOVERY_RECORDED" && event.fromAgentId === pledge.toAgentId));
    const incoming = edges.filter(edge => edge.type === "guarantee" && edge.toAgentId === agent.id);
    const own = resolved || debt === "0" ? 0n : BigInt(debt) - BigInt(sum(incoming.map(edge => edge.amountBaseUnits)));
    return {
      ...agent, ownDebtBaseUnits: resolved ? "0" : debt,
      collateralLockedBaseUnits: String(own + BigInt(sum(activePledges.map(edge => edge.amountBaseUnits)))),
      activeGuarantees: activePledges,
    };
  });
  const inspected = agents.find(agent => agent.id === selected);
  const relationship = edgeIndex === "" ? undefined : edges[Number(edgeIndex)];
  const name = (id: string | null) => agents.find(agent => agent.id === id)?.name ?? "Lender vault";

  useEffect(() => {
    const media = matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => setReduced(media.matches);
    sync();
    media.addEventListener("change", sync);
    return () => media.removeEventListener("change", sync);
  }, []);

  useEffect(() => {
    if (!playing || seq >= events.length) return;
    const timer = window.setTimeout(() => {
      setSeq(seq + 1);
      if (seq + 1 >= events.length) setPlaying(false);
    }, 700);
    return () => window.clearTimeout(timer);
  }, [seq, events.length, playing]);

  function seek(value: number) {
    setPlaying(false);
    setSeq(value);
  }

  function show3d() {
    if (!document.createElement("canvas").getContext("webgl2")) {
      setUnsupported(true);
      return;
    }
    setView("3d");
  }

  return <section className="panel replay">
    <div className="section-head"><div><h2>Network replay</h2><p>{simulation ? "Hypothetical portfolio" : "Confirmed local chain"}</p></div>
      <div className="controls"><button aria-pressed={view === "table"} onClick={() => setView("table")}>2D / table view</button>
        <button aria-pressed={view === "3d"} onClick={show3d}>3D view</button></div></div>
    {unsupported && <p role="status">WebGL 2 is unavailable. Network positions are shown in the table.</p>}
    <div className="playback">
      <div className="controls"><button disabled={playing || events.length === 0} onClick={() => {
        if (seq >= events.length) setSeq(0);
        setPlaying(true);
      }}>Play</button><button disabled={!playing} onClick={() => setPlaying(false)}>Pause</button>
        <button disabled={seq >= events.length} onClick={() => seek(seq + 1)}>Step</button>
        <button onClick={() => seek(0)}>Reset</button></div>
      <label>Replay position<input aria-label="Replay position" type="range" min={0} max={events.length}
        value={seq} onChange={event => seek(Number(event.target.value))} />
        <output>{seq} / {events.length}</output></label>
    </div>
    <div data-testid="network-graph" data-seq={seq} data-event-type={active?.type}>
      {view === "3d" ? <>
        <div className="scene"><Scene agents={agents} edges={edges} active={active} defaults={defaulted}
          playing={playing && !reduced} inspect={setSelected} />
          <div className="scene-event" aria-hidden="true">
            <strong>{active ? readable(active.type) : "Network ready"}</strong>
            {active && <span>
              {active.fromAgentId && name(active.fromAgentId)}
              {active.toAgentId && ((active.fromAgentId ? " → " : "Lender vault → ") + name(active.toAgentId))}
              {active.amountBaseUnits !== "0" && " · " + money(active.amountBaseUnits) + " mockUSDC"}
              {active.round !== undefined && " · Round " + active.round}
            </span>}
          </div>
          <button className="vault-inspect" onClick={() => setSelected("vault")}>Inspect lender vault</button>
          <p className="scene-help">Drag to orbit · Scroll or pinch to zoom · Select an agent to inspect</p>
        </div>
        <ul className="scene-agents">{agents.map(agent => <li key={agent.id}><Inspect agent={agent}
          defaulted={defaulted.includes(agent.id)} select={setSelected} /></li>)}</ul>
      </> : <table aria-label="Network positions"><thead><tr><th scope="col">Agent</th><th scope="col">Status</th>
        <th scope="col">{simulation ? "Modeled debt" : "Free"}</th><th scope="col">Locked</th></tr></thead><tbody>
        {agents.map(agent => <tr key={agent.id}><th scope="row"><Inspect agent={agent}
          defaulted={defaulted.includes(agent.id)} select={setSelected} /></th>
          <td>{defaulted.includes(agent.id) ? "Default" : "Healthy"}</td>
          <td>{money(simulation ? agent.ownDebtBaseUnits : agent.collateralFreeBaseUnits)}</td>
          <td>{money(agent.collateralLockedBaseUnits)}</td></tr>)}</tbody></table>}
    </div>
    <div className="legend"><span className="guarantee">Guarantee</span><span className="dependency">Service dependency</span>
      <span className="transfer">Fund / repay</span><span className="claim">Guarantee claim</span></div>
    {edges.length > 0 && <label>Inspect relationship<select value={edgeIndex} onChange={event => setEdgeIndex(event.target.value)}>
      <option value="">Select a relationship</option>{edges.map((edge, i) => <option key={i} value={i}>
        {name(edge.fromAgentId)} → {name(edge.toAgentId)} · {edge.type}</option>)}</select></label>}
    {relationship && <p>{name(relationship.fromAgentId)} → {name(relationship.toAgentId)} · {money(relationship.amountBaseUnits)} mockUSDC</p>}
    {inspected && <section className="inspector" aria-label="Agent inspector"><h3>{inspected.name}</h3>
      <p>{defaulted.includes(inspected.id) ? "Defaulted" : "Healthy"} · {inspected.sector}</p>
      {simulation ? <div className="metrics compact">
        <Amount label="Modeled outstanding" value={inspected.ownDebtBaseUnits} test="own-debt" />
        <Amount label="Modeled locked collateral" value={inspected.collateralLockedBaseUnits} test="collateral-locked" />
        <Amount label="Outgoing modeled commitments" value={sum(inspected.activeGuarantees.map(edge => edge.amountBaseUnits))} />
      </div> : <AgentMetrics agent={inspected} />}
    </section>}
    {selected === "vault" && <section className="inspector" aria-label="Vault inspector"><h3>Lender vault</h3>
      {simulation ? <p>Hypothetical credit source for the synthetic portfolio.</p> :
        <Amount label="Available lender cash" value={network.lenderCashBaseUnits} />}</section>}
    <h3>Event log</h3>
    <ol ref={log} className="event-log" data-testid="event-log" data-seq={seq}>
      {events.map(event => <li key={event.seq} aria-current={seq === event.seq ? "true" : undefined}
        data-seq={event.seq} data-event-type={event.type} data-amount={event.amountBaseUnits}>
        <button onClick={() => seek(event.seq)}><span>{event.seq}</span>
          <strong>{readable(event.type)}</strong><span>{event.fromAgentId || event.toAgentId ? name(event.fromAgentId) : ""}
            {event.toAgentId ? " → " + name(event.toAgentId) : ""}</span><span>{money(event.amountBaseUnits)}</span></button>
      </li>)}
    </ol>
    {events.length === 0 && <p>No confirmed events yet.</p>}
  </section>;
}

function Inspect({ agent, defaulted, select }: { agent: Agent; defaulted: boolean; select: (id: string) => void }) {
  return <button className="inspect" aria-label={"Inspect agent " + agent.name} onClick={() => select(agent.id)}>
    <span className={defaulted ? "default-mark" : "healthy-mark"} aria-hidden="true">{defaulted ? "×" : "✓"}</span> {agent.name}
  </button>;
}
