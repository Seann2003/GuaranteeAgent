"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Amount, useAction } from "./dashboard";
import { api, methods, money, post, read, write, type Activity, type Dependency, type Method, type Network, type Run, type Session } from "./model";
import { NetworkReplay } from "./replay";

export function RiskLab({ network, session }: { network: Network; session: Session }) {
  const [seed, setSeed] = useState("713");
  const [strategy, setStrategy] = useState<Method>("risk_scored");
  const [shock, setShock] = useState(2000);
  const [cap, setCap] = useState(10000);
  const [defaults, setDefaults] = useState<string[]>([]);
  const [dependencies, setDependencies] = useState<Dependency[]>([]);
  const [run, setRun] = useState<Run>();
  const [events, setEvents] = useState<Activity[]>([]);
  const [loadError, setLoadError] = useState("");
  const { act, busy, error } = useAction();
  const { agents } = network;

  useEffect(() => {
    const id = read<string>("run");
    if (id) {
      void Promise.all([api<Run>("/simulations/" + id, session), api<Activity[]>("/simulations/" + id + "/events", session)])
        .then(([result, trace]) => { setRun(result); setEvents(trace); })
        .catch(failure => setLoadError(failure.message));
    }
  }, [session]);

  function preset() {
    const [borrower, alpha, beta] = agents;
    setDefaults([borrower.id]);
    setDependencies([
      { providerId: borrower.id, dependentId: alpha.id, costBaseUnits: "900000000" },
      { providerId: alpha.id, dependentId: beta.id, costBaseUnits: "900000000" },
    ]);
    setShock(2000);
  }

  function updateDependency(index: number, key: keyof Dependency, value: string) {
    setDependencies(items => items.map((item, i) => i === index ? { ...item, [key]: value } : item));
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void act(async () => {
      const { id } = await api<{ id: string }>("/simulations", session, post({
        seed: Number(seed), strategy, initialDefaultAgentIds: defaults, priceShocksBps: { mockUSDC: shock },
        dependencies, guaranteeCapBps: cap,
      }));
      const [result, trace] = await Promise.all([
        api<Run>("/simulations/" + id, session), api<Activity[]>("/simulations/" + id + "/events", session),
      ]);
      write("run", id);
      setRun(result);
      setEvents(trace);
    });
  }

  function exportRun() {
    const url = URL.createObjectURL(new Blob([JSON.stringify({ run, events }, null, 2)], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "agn-simulation-" + run?.id + ".json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return <>
    <form className="panel scenario" onSubmit={submit}>
      <div className="section-head"><h2>Scenario controls</h2><button type="button" onClick={preset}>Load cascade scenario</button></div>
      <div className="form-grid">
        <label>Seed<input type="number" min={0} max={4294967295} required value={seed} onChange={event => setSeed(event.target.value)} /></label>
        <label>Guarantee strategy<select value={strategy} onChange={event => setStrategy(event.target.value as Method)}>
          {Object.entries(methods).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
        </select></label>
        <label>Collateral shock<input type="range" aria-label="Collateral shock" min={0} max={10000} step={100}
          value={shock} onChange={event => setShock(Number(event.target.value))} /><output>{shock / 100}% haircut</output></label>
        <label>Guarantee cap<input type="range" aria-label="Guarantee cap" min={0} max={10000} step={100}
          value={cap} onChange={event => setCap(Number(event.target.value))} /><output>{cap / 100}% of modeled cap</output></label>
      </div>
      <fieldset><legend>Initial defaults</legend><div className="controls">
        {agents.map(agent => <label className="check" key={agent.id}><input type="checkbox" checked={defaults.includes(agent.id)}
          onChange={event => setDefaults(event.target.checked ? [...defaults, agent.id] : defaults.filter(id => id !== agent.id))} />{agent.name}</label>)}
      </div></fieldset>
      <fieldset><legend>Service dependencies</legend>
        {dependencies.map((relationship, index) => <div className="dependency-row" key={index}>
          <label>Provider<select value={relationship.providerId} onChange={event => updateDependency(index, "providerId", event.target.value)}>
            {agents.map(agent => <option value={agent.id} key={agent.id}>{agent.name}</option>)}</select></label>
          <label>Dependent<select value={relationship.dependentId} onChange={event => updateDependency(index, "dependentId", event.target.value)}>
            {agents.map(agent => <option value={agent.id} key={agent.id}>{agent.name}</option>)}</select></label>
          <label>Replacement cost (base units)<input required inputMode="numeric" pattern="0|[1-9][0-9]*" value={relationship.costBaseUnits}
            onChange={event => updateDependency(index, "costBaseUnits", event.target.value)} /></label>
          <button type="button" onClick={() => setDependencies(items => items.filter((_, i) => i !== index))}>Remove</button>
        </div>)}
        <button type="button" onClick={() => setDependencies(items => [...items, {
          providerId: agents[0].id, dependentId: agents[1].id, costBaseUnits: "900000000",
        }])}>Add dependency</button>
      </fieldset>
      <div className="controls"><button className="primary" disabled={busy || defaults.length === 0}>Run simulation</button>
        {run && <button type="button" onClick={exportRun}>Export run</button>}
        <span data-testid="simulation-status" role="status">{busy ? "Running…" : run ? "Completed" : "Ready"}</span></div>
      {(error || loadError) && <p role="alert">{error || loadError}</p>}
    </form>
    {run && <>
      <div className="metrics">
        <div className="amount"><span>Propagation rounds</span><strong>{run.metrics.propagationRounds}</strong></div>
        <Amount label="Defaulted principal" value={run.metrics.defaultedPrincipalBaseUnits} />
        <Amount label="Recovered" value={run.metrics.recoveryBaseUnits} /><Amount label="Lender loss" value={run.metrics.lossBaseUnits} />
      </div>
      <NetworkReplay network={network} edges={run.edges} events={events} simulation key={run.id} />
      <section className="panel"><h2>Strategy outcomes</h2><p>Same seed and shock across all strategies. Portfolio credit varies with the allocation method.</p>
        <table aria-label="Strategy comparison"><thead><tr><th scope="col">Strategy</th><th scope="col">Credit</th><th scope="col">Loss</th><th scope="col">Defaults</th></tr></thead>
          <tbody>{Object.entries(run.comparisons).map(([key, metrics]) => <tr key={key}>
            <th scope="row">{methods[key as Method]}</th><td>{money(metrics.portfolioCreditBaseUnits)}</td>
            <td>{money(metrics.lossBaseUnits)}</td><td>{metrics.defaultCount}</td>
          </tr>)}</tbody></table>
        <p>Hypothetical default probabilities and shocks. The benchmark uses August 5, 2024 as a historical price anchor.</p>
      </section>
    </>}
  </>;
}
